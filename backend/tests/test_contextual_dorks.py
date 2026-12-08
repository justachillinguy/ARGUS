from app.services.contextual_dorks import compile_contextual_dorks


def test_contextual_queries_include_exact_phrase_post_and_direct_search_urls():
    result = compile_contextual_dorks(
        username="sample_user", platform="instagram", post_url="https://www.instagram.com/p/abc/",
        phrase='A "quoted" public comment', after="2026-01-01", before="2026-12-01",
    )
    queries = result["queries"]
    assert queries and all(not item["executed"] for item in queries)
    assert any('site:instagram.com "sample_user"' in item["query"] for item in queries)
    assert any('"A \\\"quoted\\\" public comment"' in item["query"] for item in queries)
    assert any('"https://www.instagram.com/p/abc/"' in item["query"] for item in queries)
    assert all("after:2026-01-01" in item["query"] and "before:2026-12-01" in item["query"] for item in queries)
    assert all(item["google_url"].startswith("https://www.google.com/search?q=") for item in queries)


def test_contextual_queries_do_not_execute_or_accept_invalid_dates_urls_and_empty_input():
    cases = [
        {},
        {"username": "x", "after": "yesterday"},
        {"username": "x", "post_url": "http://127.0.0.1/private"},
        {"username": "x", "before": "2025-01-01", "after": "2025-02-01"},
    ]
    for kwargs in cases:
        try:
            compile_contextual_dorks(**kwargs)
        except ValueError:
            pass
        else:
            raise AssertionError(f"invalid query input accepted: {kwargs}")
