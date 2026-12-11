from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import re
from urllib.parse import quote
from app.collectors.base import Collector, CollectionResult, entity, evidence
from app.collectors.safe_http import SafeFetchError, safe_http_get
from app.core.config import settings
from app.services.breach_intel import build_breach_remediation
from app.services.probability import probability_assessment


def _password_data_implicated(value) -> bool:
    """Retain only whether provider metadata implicates passwords, never its raw label/value."""
    normalized = re.sub(r"[^a-z]", "", str(value or "").lower())[:32]
    return normalized in {"plaintext", "easytocrack"}


def _provider_bool(value):
    if type(value) is bool:
        return value
    if isinstance(value, str):
        if value.casefold() == "yes":
            return True
        if value.casefold() == "no":
            return False
    return None


class EmailBreachCollector(Collector):
    module_id = "email.breaches"
    name = "Email breach & infostealer exposure"
    description = "Checks XposedOrNot and Hudson Rock Cavalier for exposure metadata and remediation steps; credential contents are intentionally excluded."
    supported_types = ("email",)
    reliability = 0.89
    execution_disabled_reason = "Account exposure checks require an account-owner verification flow."

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        breaches_found: list[dict] = []
        seen_names: set[str] = set()
        sources_checked: list[str] = []
        breach_metrics: dict = {}

        provider_outcomes: dict[str, str] = {}

        # 1. XposedOrNot public breach analytics
        xon_url = f"https://api.xposedornot.com/v1/breach-analytics?email={quote(target, safe='')}"
        try:
            st, _, body = safe_http_get(xon_url, {"Accept": "application/json"}, max_bytes=2_500_000)
            sources_checked.append(f"XposedOrNot ({st})")
            if st == 404:
                provider_outcomes["XposedOrNot"] = "no_match_reported"
            elif st != 200:
                provider_outcomes["XposedOrNot"] = "rate_limited" if st == 429 else "provider_error"
            else:
                payload = json.loads(body.decode("utf-8", errors="strict"))
                if not isinstance(payload, dict) or payload.get("error") or payload.get("Error"):
                    raise ValueError("Invalid analytics response")
                details = payload.get("ExposedBreaches")
                if "ExposedBreaches" in payload and details is None and payload.get("BreachesSummary") == {"site": ""}:
                    exposed = []
                elif isinstance(details, dict):
                    exposed = details.get("breaches_details")
                else:
                    raise ValueError("Invalid analytics response")
                if not isinstance(exposed, list) or any(not isinstance(item, dict) or not isinstance(item.get("breach"), str) or not item["breach"].strip() for item in exposed):
                    raise ValueError("Invalid breach detail records")
                provider_outcomes["XposedOrNot"] = "matches_reported" if exposed else "no_match_reported"
                for item in exposed:
                    name = item.get("breach")
                    if name and name.lower() not in seen_names:
                        seen_names.add(name.lower())
                        xposed_data = item.get("xposed_data") or ""
                        data_classes = [part.strip() for part in str(xposed_data).split(";") if part.strip()]
                        refs_raw = item.get("references") or ""
                        refs = [r.strip() for r in str(refs_raw).split(",") if r.strip().startswith("http")] if isinstance(refs_raw, str) else (refs_raw if isinstance(refs_raw, list) else [])
                        breaches_found.append({
                            "name": name,
                            "date": str(item.get("xposed_date") or ""),
                            "domain": item.get("domain") or "",
                            "industry": item.get("industry") or "",
                            "xposed_records": item.get("xposed_records"),
                            "password_data_implicated": _password_data_implicated(item.get("password_risk")),
                            "verified": _provider_bool(item.get("verified")),
                            "searchable": _provider_bool(item.get("searchable")),
                            "data_classes": data_classes,
                            "logo_url": item.get("logo") or "",
                            "references": refs[:6],
                            "provider": "XposedOrNot",
                        })
        except (SafeFetchError, ValueError, UnicodeError):
            provider_outcomes["XposedOrNot"] = "provider_error"
        if provider_outcomes.get("XposedOrNot") in {"provider_error", "rate_limited"}:
            result.warnings.append("XposedOrNot could not complete its lookup; exposure status is unknown.")

        # 2. Hudson Rock Cavalier public infostealer check
        hr_url = f"https://cavalier.hudsonrock.com/api/json/v2/osint-tools/search-by-email?email={quote(target, safe='')}"
        stealers: list[dict] = []
        try:
            st, _, body = safe_http_get(hr_url, {"Accept": "application/json"})
            sources_checked.append(f"HudsonRock ({st})")
            if st == 404:
                provider_outcomes["HudsonRock"] = "no_match_reported"
            elif st != 200:
                provider_outcomes["HudsonRock"] = "rate_limited" if st == 429 else "provider_error"
            else:
                hr = json.loads(body.decode("utf-8", errors="strict"))
                if not isinstance(hr, dict) or not isinstance(hr.get("stealers"), list):
                    raise ValueError("Invalid infostealer response")
                stealers = hr["stealers"]
                if any(not isinstance(item, dict) for item in stealers):
                    raise ValueError("Invalid infostealer records")
                provider_outcomes["HudsonRock"] = "partial" if len(stealers) > 20 else ("matches_reported" if stealers else "no_match_reported")
                for idx, stealer in enumerate(stealers[:20]):
                    # Keep exposure metadata only; never retain credential fragments, host paths, or login inventories.
                    bname = f"Infostealer exposure #{idx + 1}"
                    breaches_found.append({
                        "name": bname,
                        "date": stealer.get("date_compromised") or "",
                        "date_uploaded": stealer.get("date_uploaded") or "",
                        "domain": "",
                        "data_classes": ["infostealer_telemetry"],
                        "provider": "Hudson Rock Cavalier",
                        "stealer_family": stealer.get("stealer_family") or "",
                        "os": stealer.get("operating_system") or "",
                        "total_corporate_services": hr.get("total_corporate_services"),
                        "total_user_services": hr.get("total_user_services"),
                        "details": f"Infostealer telemetry reported by Hudson Rock Cavalier (OS: {stealer.get('operating_system') or 'unknown'}); host/device identifiers and credential inventories are intentionally withheld.",
                        "references": ["https://www.hudsonrock.com/"],
                    })
        except (SafeFetchError, ValueError, UnicodeError):
            provider_outcomes["HudsonRock"] = "provider_error"
        if provider_outcomes.get("HudsonRock") in {"provider_error", "rate_limited", "partial"}:
            result.warnings.append("Hudson Rock results are unavailable or incomplete; do not infer absence.")

        for item in breaches_found:
            name = item["name"]
            item["remediation"] = build_breach_remediation(item)
            prob_score = 0.94 if item.get("verified") is True or item["provider"] == "Hudson Rock Cavalier" else 0.86
            item["probability"] = probability_assessment(
                prob_score,
                source_count=1,
                verification_status="third_party_reported",
                extra_factors=[f"Provider: {item['provider']}", f"Exposed classes: {len(item.get('data_classes') or [])}"],
            )
            label = f"{name} ({item['date']})" if item.get("date") else name
            result.entities.append(entity("breach", name, label, item, prob_score))
            result.relationships.append({
                "source": target,
                "target": name,
                "type": "exposed_in_breach",
                "explanation": f"{item['provider']} reports this email appeared in the '{name}' breach/exposure dataset.",
                "confidence": prob_score,
            })

        result.evidence.append(evidence(
            self.module_id,
            "Email breach exposure feeds",
            "https://xposedornot.com/",
            {
                "email": target,
                "sources_checked": sources_checked,
                "provider_outcomes": provider_outcomes,
                "breach_count": len(breaches_found),
                "infostealer_hits": len(stealers),
                "breach_metrics": breach_metrics,
                "breaches": breaches_found,
            },
            0.89,
            "third_party_reported",
        ))
        if not breaches_found:
            if provider_outcomes and all(status == "no_match_reported" for status in provider_outcomes.values()):
                result.warnings.append("The checked providers reported no matching records; this does not establish that the address is safe.")
            else:
                result.warnings.append("No records were retained, but at least one provider did not complete successfully. Exposure status is unknown.")
        return result


class EmailPlatformsCollector(Collector):
    module_id = "email.platforms"
    name = "Signed-up platforms & linked accounts"
    description = "Checks public account registries, avatars, PGP keyservers and sign-up verification endpoints for services linked to the email."
    supported_types = ("email",)

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        email_lower = target.lower()
        local_part = email_lower.split("@", 1)[0]
        md5_hash = hashlib.md5(email_lower.encode("utf-8")).hexdigest()
        findings: list[dict] = []

        # Extract local username handle for optional pivoting
        if len(local_part) >= 2:
            result.entities.append(entity("username", local_part, f"Email handle ({local_part})", {"derived_from": email_lower}, 0.7))
            result.relationships.append({
                "source": target,
                "target": local_part,
                "type": "derives_username",
                "explanation": "Local part of the email address; commonly reused as a handle, though not proof of identity.",
                "confidence": 0.7,
            })

        def check_gravatar() -> dict:
            url = f"https://en.gravatar.com/{md5_hash}.json"
            try:
                st, _, body = safe_http_get(url, {"Accept": "application/json"})
                if st == 200:
                    data = json.loads(body.decode("utf-8", errors="replace"))
                    entry = (data.get("entry") or [{}])[0]
                    return {
                        "platform": "Gravatar / WordPress",
                        "registered": True,
                        "url": entry.get("profileUrl") or f"https://gravatar.com/{md5_hash}",
                        "display_name": entry.get("displayName") or entry.get("preferredUsername") or "",
                        "avatar_url": entry.get("thumbnailUrl") or "",
                        "accounts": entry.get("accounts") or [],
                        "urls": entry.get("urls") or [],
                    }
                return {"platform": "Gravatar / WordPress", "registered": False, "http_status": st}
            except (SafeFetchError, json.JSONDecodeError) as exc:
                return {"platform": "Gravatar / WordPress", "registered": None, "error": str(exc)[:100]}

        def check_github() -> dict:
            url = f"https://api.github.com/search/users?q={quote(email_lower, safe='')}+in:email"
            try:
                st, _, body = safe_http_get(url, {"Accept": "application/json"})
                if st == 200:
                    data = json.loads(body.decode("utf-8", errors="replace"))
                    items = data.get("items") or []
                    if items:
                        first = items[0]
                        return {
                            "platform": "GitHub",
                            "registered": True,
                            "url": first.get("html_url") or f"https://github.com/{first.get('login')}",
                            "username": first.get("login"),
                            "avatar_url": first.get("avatar_url") or "",
                        }
                    return {"platform": "GitHub", "registered": False}
                return {"platform": "GitHub", "registered": None, "http_status": st}
            except (SafeFetchError, json.JSONDecodeError) as exc:
                return {"platform": "GitHub", "registered": None, "error": str(exc)[:100]}

        def check_openpgp() -> dict:
            url = f"https://keys.openpgp.org/vks/v1/by-email/{quote(email_lower, safe='')}"
            try:
                st, _, body = safe_http_get(url)
                if st == 200 and b"BEGIN PGP PUBLIC KEY BLOCK" in body:
                    return {"platform": "OpenPGP Keyserver", "registered": True, "url": url, "key_bytes": len(body)}
                return {"platform": "OpenPGP Keyserver", "registered": False if st == 404 else None, "http_status": st}
            except SafeFetchError as exc:
                return {"platform": "OpenPGP Keyserver", "registered": None, "error": str(exc)[:100]}

        def check_proton_pks() -> dict:
            url = f"https://api.protonmail.ch/pks/lookup?op=index&search={quote(email_lower, safe='')}"
            try:
                st, _, body = safe_http_get(url)
                text = body.decode("utf-8", errors="replace")
                if st == 200 and f"<{email_lower}>" in text.lower():
                    return {"platform": "Proton Mail", "registered": True, "url": url, "raw_index": text[:300]}
                return {"platform": "Proton Mail", "registered": False if st in {200, 404} else None, "http_status": st}
            except SafeFetchError as exc:
                return {"platform": "Proton Mail", "registered": None, "error": str(exc)[:100]}

        def check_spotify() -> dict:
            url = f"https://spclient.wg.spotify.com/signup/public/v1/account?validate=1&email={quote(email_lower, safe='')}"
            try:
                st, _, body = safe_http_get(url, {"Accept": "application/json"})
                if st == 200:
                    data = json.loads(body.decode("utf-8", errors="replace"))
                    err_msg = str((data.get("errors") or {}).get("email") or "").lower()
                    is_reg = data.get("status") == 20 or "already registered" in err_msg
                    return {"platform": "Spotify", "registered": bool(is_reg), "url": "https://www.spotify.com/"}
                return {"platform": "Spotify", "registered": None, "http_status": st}
            except (SafeFetchError, json.JSONDecodeError) as exc:
                return {"platform": "Spotify", "registered": None, "error": str(exc)[:100]}

        def check_chess() -> dict:
            url = f"https://www.chess.com/callback/email/available?email={quote(email_lower, safe='')}"
            try:
                st, _, body = safe_http_get(url, {"Accept": "application/json"})
                if st in {200, 226}:
                    data = json.loads(body.decode("utf-8", errors="replace"))
                    if "isEmailAvailable" in data:
                        return {"platform": "Chess.com", "registered": not bool(data["isEmailAvailable"]), "url": "https://www.chess.com/"}
                return {"platform": "Chess.com", "registered": None, "http_status": st}
            except (SafeFetchError, json.JSONDecodeError) as exc:
                return {"platform": "Chess.com", "registered": None, "error": str(exc)[:100]}

        def check_duolingo() -> dict:
            url = f"https://www.duolingo.com/2017-06-30/users?email={quote(email_lower, safe='')}"
            try:
                st, _, body = safe_http_get(url, {"Accept": "application/json"})
                if st == 200:
                    data = json.loads(body.decode("utf-8", errors="replace"))
                    users = data.get("users") or []
                    if users:
                        u0 = users[0]
                        return {
                            "platform": "Duolingo",
                            "registered": True,
                            "url": f"https://www.duolingo.com/profile/{u0.get('username')}" if u0.get("username") else "https://www.duolingo.com/",
                            "username": u0.get("username"),
                            "display_name": u0.get("name"),
                        }
                    return {"platform": "Duolingo", "registered": False}
                return {"platform": "Duolingo", "registered": None, "http_status": st}
            except (SafeFetchError, json.JSONDecodeError) as exc:
                return {"platform": "Duolingo", "registered": None, "error": str(exc)[:100]}

        def check_microsoft_realm() -> dict:
            url = f"https://login.microsoftonline.com/common/userrealm/{quote(email_lower, safe='')}?api-version=2.1"
            try:
                st, _, body = safe_http_get(url, {"Accept": "application/json"})
                if st == 200:
                    data = json.loads(body.decode("utf-8", errors="replace"))
                    ns_type = data.get("NameSpaceType")
                    return {
                        "platform": "Microsoft / Entra ID",
                        "registered": None,
                        "signal": "email_domain_realm",
                        "matched_by": "email_domain",
                        "url": "https://login.microsoftonline.com/",
                        "namespace_type": ns_type,
                        "federation_brand": data.get("FederationBrandName") or "",
                        "account_note": "This endpoint identifies the email domain's sign-in realm; it does not verify that this mailbox has an account.",
                    }
                return {"platform": "Microsoft / Entra ID", "registered": None, "http_status": st}
            except (SafeFetchError, json.JSONDecodeError) as exc:
                return {"platform": "Microsoft / Entra ID", "registered": None, "error": str(exc)[:100]}

        def check_github_commits() -> dict:
            url = f"https://api.github.com/search/commits?q=author-email:{quote(email_lower, safe='')}&per_page=5"
            try:
                st, _, body = safe_http_get(url, {"Accept": "application/vnd.github+json"})
                if st == 200:
                    data = json.loads(body.decode("utf-8", errors="replace"))
                    items = data.get("items") or []
                    if items:
                        first_author = items[0].get("author") or {}
                        login = first_author.get("login") or ""
                        return {
                            "platform": "GitHub (Commits)",
                            "registered": True,
                            "url": first_author.get("html_url") or (f"https://github.com/{login}" if login else "https://github.com/"),
                            "username": login,
                            "avatar_url": first_author.get("avatar_url") or "",
                            "commit_count": data.get("total_count", len(items)),
                        }
                    return {"platform": "GitHub (Commits)", "registered": False}
                return {"platform": "GitHub (Commits)", "registered": None, "http_status": st}
            except (SafeFetchError, json.JSONDecodeError) as exc:
                return {"platform": "GitHub (Commits)", "registered": None, "error": str(exc)[:100]}

        def check_gitlab() -> dict:
            url = f"https://gitlab.com/api/v4/users?search={quote(email_lower, safe='')}"
            try:
                st, _, body = safe_http_get(url, {"Accept": "application/json"})
                if st == 200:
                    rows = json.loads(body.decode("utf-8", errors="replace"))
                    if isinstance(rows, list) and rows:
                        u = rows[0]
                        uname = u.get("username") or ""
                        return {
                            "platform": "GitLab",
                            "registered": True,
                            "url": u.get("web_url") or f"https://gitlab.com/{uname}",
                            "username": uname,
                            "display_name": u.get("name") or uname,
                            "avatar_url": u.get("avatar_url") or "",
                        }
                    return {"platform": "GitLab", "registered": False}
                return {"platform": "GitLab", "registered": None, "http_status": st}
            except (SafeFetchError, json.JSONDecodeError) as exc:
                return {"platform": "GitLab", "registered": None, "error": str(exc)[:100]}

        def check_ubuntu_keyserver() -> dict:
            url = f"https://keyserver.ubuntu.com/pks/lookup?op=index&options=mr&search={quote(email_lower, safe='')}"
            try:
                st, _, body = safe_http_get(url)
                text = body.decode("utf-8", errors="replace")
                if st == 200 and f"<{email_lower}>" in text.lower():
                    return {"platform": "Ubuntu PGP Keyserver", "registered": True, "url": url}
                return {"platform": "Ubuntu PGP Keyserver", "registered": False if st in {200, 404} else None, "http_status": st}
            except SafeFetchError as exc:
                return {"platform": "Ubuntu PGP Keyserver", "registered": None, "error": str(exc)[:100]}

        def check_google_provider() -> dict:
            dom = email_lower.split("@", 1)[1]
            if dom in {"gmail.com", "googlemail.com"}:
                return {"platform": "Google", "registered": None, "signal": "mailbox_provider_domain", "matched_by": "email_domain", "url": "https://accounts.google.com/", "account_note": "Gmail domain detected; the address itself was not independently verified by a public Google account endpoint."}
            try:
                st, _, body = safe_http_get(f"https://dns.google/resolve?name={quote(dom)}&type=MX", {"Accept": "application/json"})
                if st == 200:
                    ans = json.loads(body.decode("utf-8", errors="replace")).get("Answer") or []
                    mx_vals = " ".join(str(a.get("data") or "").lower() for a in ans)
                    if "google.com" in mx_vals or "googlemail.com" in mx_vals:
                        return {"platform": "Google Workspace", "registered": None, "signal": "mail_provider_domain", "matched_by": "email_domain", "url": "https://workspace.google.com/", "display_name": dom, "account_note": "MX records identify the domain's mail provider; they do not verify that this mailbox has an account."}
                    if "protonmail.ch" in mx_vals or "proton.ch" in mx_vals:
                        return {"platform": "Proton Mail (Domain MX)", "registered": None, "signal": "mail_provider_domain", "matched_by": "email_domain", "url": "https://proton.me/", "display_name": dom, "account_note": "MX records identify the domain's mail provider; they do not verify that this mailbox has an account."}
                    if "fastmail.com" in mx_vals:
                        return {"platform": "Fastmail (Domain MX)", "registered": None, "signal": "mail_provider_domain", "matched_by": "email_domain", "url": "https://www.fastmail.com/", "display_name": dom, "account_note": "MX records identify the domain's mail provider; they do not verify that this mailbox has an account."}
                    if "zoho." in mx_vals:
                        return {"platform": "Zoho Mail (Domain MX)", "registered": None, "signal": "mail_provider_domain", "matched_by": "email_domain", "url": "https://www.zoho.com/mail/", "display_name": dom, "account_note": "MX records identify the domain's mail provider; they do not verify that this mailbox has an account."}
                    if "icloud.com" in mx_vals:
                        return {"platform": "Apple iCloud Mail (Domain MX)", "registered": None, "signal": "mail_provider_domain", "matched_by": "email_domain", "url": "https://www.icloud.com/mail", "display_name": dom, "account_note": "MX records identify the domain's mail provider; they do not verify that this mailbox has an account."}
                    if "yandex." in mx_vals:
                        return {"platform": "Yandex Mail (Domain MX)", "registered": None, "signal": "mail_provider_domain", "matched_by": "email_domain", "url": "https://mail.yandex.com/", "display_name": dom, "account_note": "MX records identify the domain's mail provider; they do not verify that this mailbox has an account."}
            except (SafeFetchError, json.JSONDecodeError):
                pass
            return {"platform": "Google", "registered": None}

        def check_google_calendar() -> dict:
            url = f"https://calendar.google.com/calendar/ical/{quote(email_lower, safe='')}/public/basic.ics"
            try:
                st, _, body = safe_http_get(url, max_redirects=2, max_bytes=300_000)
                if st == 200 and b"BEGIN:VCALENDAR" in body:
                    return {"platform": "Google Calendar", "registered": True, "url": url}
                return {"platform": "Google Calendar", "registered": False if st == 404 else None, "http_status": st}
            except SafeFetchError as exc:
                return {"platform": "Google Calendar", "registered": None, "error": str(exc)[:100]}

        def check_mailvelope_pgp() -> dict:
            url = f"https://keys.mailvelope.com/api/v1/key?email={quote(email_lower, safe='')}"
            try:
                st, _, body = safe_http_get(url, {"Accept": "application/json"})
                if st == 200 and b"publicKeyArmored" in body:
                    return {"platform": "Mailvelope PGP Keyserver", "registered": True, "url": url}
                return {"platform": "Mailvelope PGP Keyserver", "registered": False if st == 404 else None, "http_status": st}
            except SafeFetchError as exc:
                return {"platform": "Mailvelope PGP Keyserver", "registered": None, "error": str(exc)[:100]}

        checks = [
            check_gravatar,
            check_github,
            check_github_commits,
            check_gitlab,
            check_openpgp,
            check_ubuntu_keyserver,
            check_mailvelope_pgp,
            check_proton_pks,
            check_spotify,
            check_chess,
            check_duolingo,
            check_microsoft_realm,
            check_google_provider,
            check_google_calendar,
        ]
        with ThreadPoolExecutor(max_workers=6) as pool:
            for fut in as_completed([pool.submit(fn) for fn in checks]):
                findings.append(fut.result())

        findings.sort(key=lambda x: (x.get("registered") is not True, x["platform"]))

        for item in findings:
            item.setdefault("matched_by", "email")
            item.setdefault("email", email_lower)
            if item.get("registered") is not True:
                continue
            platform = item["platform"]
            entity_val = item.get("url") or f"{platform}:{email_lower}"
            label = f"{platform} ({item.get('username') or item.get('display_name') or 'registered'})"
            result.entities.append(entity("social_profile", entity_val, label, item, 0.92))
            result.relationships.append({
                "source": target,
                "target": entity_val,
                "type": "registered_on",
                "explanation": f"Public account verification on {platform} indicates this email address has an associated account or key.",
                "confidence": 0.92,
            })
            if item.get("avatar_url"):
                av = item["avatar_url"]
                result.entities.append(entity("image", av, f"{platform} avatar", {"image_url": av, "platform": platform}, 0.88))
                result.relationships.append({
                    "source": entity_val,
                    "target": av,
                    "type": "uses_avatar",
                    "explanation": f"Account on {platform} publishes this avatar image.",
                    "confidence": 0.88,
                })
            if item.get("username"):
                uname = str(item["username"]).strip()
                result.entities.append(entity("username", uname, f"{platform} username", {"platform": platform, "matched_email": email_lower}, 0.9))
                result.relationships.append({
                    "source": entity_val,
                    "target": uname,
                    "type": "uses_handle",
                    "explanation": f"{platform} account uses handle '{uname}'.",
                    "confidence": 0.9,
                })
            if item.get("display_name"):
                dname = str(item["display_name"]).strip()
                if len(dname) >= 2 and "@" not in dname:
                    result.entities.append(entity("person", dname, f"Possible name ({platform})", {"source": platform}, 0.82))
                    result.relationships.append({
                        "source": entity_val,
                        "target": dname,
                        "type": "possible_name",
                        "explanation": f"{platform} profile displays '{dname}'.",
                        "confidence": 0.82,
                    })
            for linked in item.get("accounts") or []:
                lurl = linked.get("url")
                sname = linked.get("shortname") or linked.get("domain") or "social"
                if lurl:
                    result.entities.append(entity("social_profile", lurl, f"{sname} (via Gravatar)", {"platform": sname, "url": lurl, "handle": linked.get("username"), "matched_by": "email_linked_account", "email": email_lower}, 0.93))
                    result.relationships.append({
                        "source": entity_val,
                        "target": lurl,
                        "type": "verified_social_link",
                        "explanation": "Gravatar profile lists this verified linked social account.",
                        "confidence": 0.93,
                    })

        # Add honest Google Play Games ecosystem correlation record (without fabricating private Play Games data)
        is_google_mailbox = email_lower.endswith(("@gmail.com", "@googlemail.com"))
        result.entities.append(entity("app", "Google Play Games", "Google Play Games", {
            "service": "Google Play Games",
            "play_package": "com.google.android.play.games",
            "play_url": "https://play.google.com/store/apps/details?id=com.google.android.play.games",
            "category": "Game / Platform",
            "developer": "Google LLC",
            "registered": None,
            "is_game": True,
            "play_games_oauth_required": True,
            "email": email_lower,
            "matched_by": "email_domain_signal" if is_google_mailbox else "platform_check",
            "account_note": (
                "Google mailbox detected (@gmail/@googlemail); direct Google Play Games Gamer ID/history lookup by email requires Google OAuth or Google Takeout JSON, "
                "while derived handles and gaming platforms are cross-checked under the email & username."
                if is_google_mailbox else
                "Direct Google Play Games Gamer ID lookup by arbitrary email requires Google OAuth or Google Takeout JSON; matching public gaming accounts are checked by handle/username."
            ),
        }, 0.75 if is_google_mailbox else 0.55))
        result.relationships.append({
            "source": target,
            "target": "Google Play Games",
            "type": "ecosystem_correlation",
            "explanation": "Google Play Games requires Google OAuth / Takeout for private email-to-gamer-tag resolution; ARGUS correlates matching handles and public gaming profiles.",
            "confidence": 0.75 if is_google_mailbox else 0.55,
        })

        registered_count = sum(1 for item in findings if item.get("registered") is True)
        result.evidence.append(evidence(
            self.module_id,
            "Email platform & registry checks",
            f"https://en.gravatar.com/{md5_hash}.json",
            {"email": target, "checked_count": len(findings), "registered_count": registered_count, "platforms": findings},
            0.9,
        ))
        return result
