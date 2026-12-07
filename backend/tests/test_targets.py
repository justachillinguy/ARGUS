import pytest
from app.services.targets import normalize_target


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
