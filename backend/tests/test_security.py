from app.core.security import hash_password, verify_password, create_access_token, decode_access_token


def test_scrypt_password_hash_roundtrip():
    stored = hash_password("StrongPassword2026")
    assert stored.startswith("scrypt$")
    assert verify_password("StrongPassword2026", stored)
    assert not verify_password("wrong-password", stored)


def test_signed_token_roundtrip():
    token = create_access_token(42)
    assert decode_access_token(token)["sub"] == "42"
