from app.services.username_variants import generate_username_variants


def test_username_variants_include_seed_and_common_separator_and_numeric_candidates():
    result = generate_username_variants("randomname", limit=100)
    values = {item["candidate"] for item in result["candidates"]}
    assert {"randomname", "random_name", "random.name", "randomname123"} <= values
    assert result["lookup_performed"] is False
    assert result["candidates"][0]["candidate"] == "randomname"
    assert all(item["status"] == "not_checked" for item in result["candidates"])
    assert all(platform["status"] == "not_checked" for item in result["candidates"] for platform in item["platforms"])


def test_multi_token_generation_uses_only_seed_tokens_and_explains_variants():
    result = generate_username_variants("random_name_dev", limit=100)
    values = {item["candidate"]: item for item in result["candidates"]}
    assert {"randomnamedev", "random.name.dev", "random_dev", "devrandomname"} <= values.keys()
    assert any("supplied token" in reason.lower() for reason in values["random_dev"]["reasons"])


def test_platform_validation_is_per_candidate_and_does_not_infer_availability():
    result = generate_username_variants("a", limit=100)
    one = next(item for item in result["candidates"] if item["candidate"] == "a")
    platforms = {item["id"]: item for item in one["platforms"]}
    assert platforms["github"]["compatible"] is True
    assert platforms["reddit"]["compatible"] is False
    assert platforms["github"]["profile_url"] == "https://github.com/a"
    assert platforms["github"]["status"] == "not_checked"


def test_unicode_normalization_and_deduplication_are_bounded():
    result = generate_username_variants("Jóse__Doe", limit=15, aliases=["Jose", "Jóse"])
    values = [item["candidate"] for item in result["candidates"]]
    assert "jose_doe" in values
    assert len(values) == len(set(values)) <= 15
    assert result["normalized_tokens"] == ["jose", "doe"]


def test_aliases_are_explicit_and_invalid_inputs_are_rejected():
    result = generate_username_variants("alpha", aliases=["beta"])
    candidate = next(item for item in result["candidates"] if item["candidate"] == "alphabeta")
    assert any("explicitly supplied alias" in reason for reason in candidate["reasons"])
    for seed, limit in [("---", 10), ("bad/user", 10), ("alpha", 0), ("alpha", 101)]:
        try:
            generate_username_variants(seed, limit=limit)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid generation request was accepted")
