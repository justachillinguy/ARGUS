"""Regression tests for app-store attribution, ranking, honest confidence, and endpoint resilience.

These tests pin the behaviour that matters for accuracy:

* a Google Play package is never attached to an Apple record by list position;
* irrelevant search-engine noise is dropped;
* catalog ranking prefers exact package/name matches;
* unverifiable results carry a reduced confidence and ``verified=False``;
* the apps endpoints return 200 even when a dependency raises.
"""
from __future__ import annotations

import json

import pytest

import app.collectors.apps_osint as apps_mod
from app.collectors.apps_osint import (
    MIN_REPORTABLE_CONFIDENCE,
    annotate_catalog_row,
    lookup_public_app,
    search_all_play_store,
    search_play_catalog,
)


def _fake_http(itunes_rows, play_search_ids, details):
    def _get(url, headers=None, max_redirects=2, max_bytes=None, **kwargs):
        if "itunes.apple.com" in url:
            return 200, {}, json.dumps({"results": itunes_rows}).encode()
        if "play.google.com/store/search" in url:
            links = "".join(f'<a href="/store/apps/details?id={pkg}">app</a>' for pkg in play_search_ids)
            return 200, {}, links.encode()
        if "details?id=" in url:
            pkg = url.split("details?id=", 1)[1].split("&", 1)[0]
            if pkg in details:
                return 200, {}, details[pkg].encode()
            return 404, {}, b""
        return 404, {}, b""

    return _get


def test_play_package_is_never_attached_by_list_position(monkeypatch):
    """The old bug assigned com.instagram.airwave to TikTok purely because of index order."""
    monkeypatch.setattr(apps_mod, "safe_http_get", _fake_http(
        itunes_rows=[
            {"trackName": "Zeta Notes", "bundleId": "com.zeta.notes", "sellerName": "Zeta Labs"},
            {"trackName": "Zeta Notes Pro", "bundleId": "com.zeta.notespro", "sellerName": "Zeta Labs"},
        ],
        play_search_ids=["com.unrelated.thing", "com.another.thing"],
        details={
            "com.unrelated.thing": '<meta property="og:title" content="Totally Different App">',
            "com.another.thing": '<meta property="og:title" content="Also Different">',
        },
    ))

    results = lookup_public_app("zeta", limit=4)
    zeta = [r for r in results if str(r.get("bundle_id", "")).startswith("com.zeta.")]
    assert zeta, "Apple results should be returned"
    for record in zeta:
        assert not record.get("play_package"), (
            f"{record['name']} was given an unverified Play package {record.get('play_package')}"
        )
    for record in results:
        assert record.get("play_package") != "com.unrelated.thing"


def test_cross_store_merge_requires_name_and_developer_corroboration(monkeypatch):
    monkeypatch.setattr(apps_mod, "safe_http_get", _fake_http(
        itunes_rows=[{"trackName": "Zeta Notes", "bundleId": "com.zeta.notes", "sellerName": "Zeta Labs"}],
        play_search_ids=["com.zeta.notes.android"],
        details={"com.zeta.notes.android": (
            '<meta property="og:title" content="Zeta Notes - Apps on Google Play">'
            '<script type="application/ld+json">{"author":{"@type":"Person","name":"Zeta Labs"}}</script>'
        )},
    ))

    results = lookup_public_app("zeta", limit=3)
    merged = next(r for r in results if r.get("bundle_id") == "com.zeta.notes")
    assert merged["play_package"] == "com.zeta.notes.android"
    assert merged["match_type"] == "cross_store_corroborated"
    assert merged["store_corroboration"] == ["apple_app_store", "google_play"]
    assert merged["confidence"] >= MIN_REPORTABLE_CONFIDENCE


def test_irrelevant_search_noise_is_dropped(monkeypatch):
    """Apple's fuzzy search returns 'Canvas by Instructure' for 'canva'; it must not be reported."""
    monkeypatch.setattr(apps_mod, "safe_http_get", _fake_http(
        itunes_rows=[
            {"trackName": "Canvas by Instructure", "bundleId": "com.instructure.icanvas", "sellerName": "Instructure Inc."},
            {"trackName": "Mein o2", "bundleId": "de.telefonica.myo2", "sellerName": "Telefónica"},
        ],
        play_search_ids=[],
        details={},
    ))

    results = lookup_public_app("canva", limit=4)
    names = {str(r.get("name")) for r in results}
    assert "Canvas by Instructure" not in names
    assert "Mein o2" not in names


def test_catalog_ranking_prefers_exact_matches():
    by_package = search_play_catalog("com.whatsapp", limit=5)
    assert by_package and by_package[0]["id"] == "com.whatsapp"

    by_name = search_play_catalog("instagram", limit=5)
    assert by_name and by_name[0]["id"] == "com.instagram.android"

    # A partial-word prefix ("canva" inside "canvasm.myo2") must not outrank a real match.
    canva = search_play_catalog("canva", limit=5)
    assert canva, "fuzzy catalog hits are still browsable"
    annotated = [annotate_catalog_row("canva", row) for row in canva]
    assert all(item["confidence"] < MIN_REPORTABLE_CONFIDENCE for item in annotated), (
        "fuzzy substring hits must stay below the reportable-confidence floor"
    )


def test_unverified_live_stub_has_low_confidence(monkeypatch):
    monkeypatch.setattr(apps_mod, "safe_http_get", _fake_http(
        itunes_rows=[],
        play_search_ids=["foo.bar.baz"],
        details={},  # listing fetch always 404s -> unverified stub
    ))

    items = search_all_play_store("foo", limit=5)
    stub = next(i for i in items if i["play_package"] == "foo.bar.baz")
    assert stub["verified"] is False
    assert stub["confidence"] <= 0.40
    assert "could not be" in stub["confidence_basis"].lower() or "not a verified" in stub["confidence_basis"].lower()


def test_lookup_never_reports_below_floor(monkeypatch):
    monkeypatch.setattr(apps_mod, "safe_http_get", _fake_http(
        itunes_rows=[{"trackName": "Totally Unrelated Widget", "bundleId": "com.x.y", "sellerName": "Nobody"}],
        play_search_ids=[],
        details={},
    ))
    for record in lookup_public_app("quantum", limit=4):
        assert float(record.get("confidence") or 0) >= MIN_REPORTABLE_CONFIDENCE


def test_apps_endpoints_return_200_when_dependencies_fail(monkeypatch):
    import app.main as main_mod

    def boom(*args, **kwargs):
        raise RuntimeError("simulated outage")

    user = object()

    monkeypatch.setattr(main_mod, "search_play_catalog", boom)
    catalog = main_mod.apps_catalog(q="whatsapp", limit=5, user=user)
    assert catalog["items"] == []
    assert catalog["warnings"] and "failed" in catalog["warnings"][0].lower()

    monkeypatch.setattr(main_mod, "search_all_play_store", boom)
    live = main_mod.apps_play_live(q="whatsapp", limit=5, user=user)
    assert live["items"] == []
    assert live["total"] == 0
    assert live["warnings"]

    monkeypatch.setattr(main_mod, "search_important_apps", boom)
    important = main_mod.important_apps(q="", category="", games_only=False, limit=10, user=user)
    assert important["items"] == []
    assert important["warnings"]


def test_apps_endpoints_return_200_normally():
    import app.main as main_mod

    user = object()
    catalog = main_mod.apps_catalog(q="whatsapp", limit=5, user=user)
    assert catalog["total_packages"] >= 20000
    assert catalog["items"] and catalog["items"][0]["id"] == "com.whatsapp"
    assert catalog["items"][0]["verified"] is True
    assert 0.0 < catalog["items"][0]["confidence"] <= 1.0
    assert catalog["warnings"] == []

    important = main_mod.important_apps(q="spotify", category="", games_only=False, limit=10, user=user)
    assert important["items"] and important["warnings"] == []


def test_app_matrix_carries_confidence_and_verification():
    from app.services.analysis import build_app_matrix

    entities = [{
        "type": "app",
        "value": "Zeta Notes",
        "label": "Zeta Notes",
        "data": {
            "service": "Zeta Notes",
            "play_package": "com.zeta.notes.android",
            "play_url": "https://play.google.com/store/apps/details?id=com.zeta.notes.android",
            "confidence": 0.94,
            "confidence_basis": "Apple and Google Play records corroborate each other.",
            "target_association_verified": True,
            "match_type": "cross_store_corroborated",
            "verified": True,
        },
    }]
    rows = build_app_matrix(entities, [])
    row = next(r for r in rows if r["service"] == "Zeta Notes")
    assert row["confidence"] == 0.94
    assert row["verification"] == "cross_store_corroborated"
    assert "corroborate" in row["confidence_basis"]


def test_app_matrix_alias_and_probabilities_do_not_inflate_weak_evidence():
    from app.services.analysis import _service_key, build_app_matrix

    assert _service_key("Notion Calendar") == "Notion Calendar"
    assert _service_key("Notion") == "Notion"

    catalog_only = build_app_matrix([{
        "type": "app", "value": "Notion", "label": "Notion",
        "confidence": 0.96, "source_count": 1,
        "data": {"service": "Notion", "play_package": "notion.id", "confidence": 0.96, "match_type": "catalog_only"},
    }], [])[0]
    assert catalog_only["confidence"] == 0.3
    assert catalog_only["probability_level"] == "low"
    assert "no target-specific" in catalog_only["confidence_basis"].lower()

    breach_only = build_app_matrix([{
        "type": "breach", "value": "Example Service", "label": "Example Service",
        "confidence": 0.72, "source_count": 1,
        "data": {"provider": "Public feed", "data_classes": ["email"]},
    }], [])[0]
    assert breach_only["confidence"] <= 0.72
    assert "Active Account Unconfirmed" in breach_only["account_status_label"]
    assert "does not confirm" in breach_only["confidence_basis"]
