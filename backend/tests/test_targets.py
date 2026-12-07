import pytest
from app.services.targets import normalize_target, resolve_target_input


def test_domain_normalization():
    assert normalize_target("domain", "ExAmPlE.COM.") == "example.com"


def test_public_ip_is_canonicalized():
    assert normalize_target("ip", "1.1.1.1") == "1.1.1.1"


def test_private_ip_is_rejected():
    with pytest.raises(ValueError, match="globally routable"):
        normalize_target("ip", "192.168.1.10")


def test_ip_ranges_are_rejected():
    with pytest.raises(ValueError, match="single public"):
        normalize_target("ip", "1.1.1.0/24")


def test_domain_path_is_rejected():
    with pytest.raises(ValueError):
        normalize_target("domain", "https://example.com/admin")


def test_email_normalizes_domain():
    assert normalize_target("email", "security@EXAMPLE.com") == "security@example.com"


def test_bad_email_is_rejected():
    with pytest.raises(ValueError):
        normalize_target("email", "not-an-email")


def test_resolve_target_input_unwraps_urls_and_rejects_credentials():
    assert resolve_target_input("domain", "https://ExAmPlE.COM/") == ("domain", "example.com")
    assert resolve_target_input("domain", "https://example.com:443") == ("domain", "example.com")
    assert resolve_target_input("domain", "https://www.instagram.com/ada_dev/") == ("url", "https://www.instagram.com/ada_dev/")
    with pytest.raises(ValueError, match="Credentials"):
        resolve_target_input("domain", "https://user:pass@example.com/")
    with pytest.raises(ValueError, match="Email"):
        resolve_target_input("domain", "alice@example.com")
