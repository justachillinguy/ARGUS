import ipaddress
import os
import re
from pathlib import Path
from urllib.parse import urlsplit
import phonenumbers

DOMAIN_RE = re.compile(r"^(?=.{1,253}$)(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[A-Za-z]{2,63}$")
EMAIL_RE = re.compile(r"^[^\s@<>]+@[^\s@<>]+\.[A-Za-z]{2,63}$")
USERNAME_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]{0,62}[A-Za-z0-9])?$")
UPLOAD_REF_RE = re.compile(r"^upload://([a-f0-9]{32}\.(?:jpg|jpeg|png|webp|gif|tif|tiff))$")
IMAGE_EXT_RE = re.compile(r"\.(?:jpg|jpeg|png|webp|gif|tif|tiff)(?:[?#].*)?$", re.IGNORECASE)
BTC_RE = re.compile(r"^(?:[13][a-km-zA-HJ-NP-Z1-9]{25,34}|bc1[ac-hj-np-z02-9]{11,71})$")
ETH_RE = re.compile(r"^0x[a-fA-F0-9]{40}$")
LTC_RE = re.compile(r"^(?:[LM3][a-km-zA-HJ-NP-Z1-9]{26,33}|ltc1[ac-hj-np-z02-9]{11,71})$")
DOGE_RE = re.compile(r"^D{1}[5-9A-HJ-NP-U]{1}[1-9A-HJ-NP-Za-km-z]{32}$")
SOL_RE = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")
ASN_RE = re.compile(r"^(?:AS)?(\d{1,10})$", re.IGNORECASE)
MD5_RE = re.compile(r"^[a-fA-F0-9]{32}$")
SHA1_RE = re.compile(r"^[a-fA-F0-9]{40}$")
SHA256_RE = re.compile(r"^[a-fA-F0-9]{64}$")
CERT_FINGERPRINT_RE = re.compile(r"^(?:sha256:)?([a-fA-F0-9]{2}(?::[a-fA-F0-9]{2}){31}|[a-fA-F0-9]{64})$", re.IGNORECASE)
ORG_SUFFIX_RE = re.compile(r"\b(?:inc|llc|ltd|corp|corporation|gmbh|ag|sa|plc|foundation|labs|technologies|systems|group|org|co)\b", re.IGNORECASE)
GAIA_ID_RE = re.compile(r"^(?:gaia:)?(\d{18,22})$", re.IGNORECASE)

UPLOADS_DIR = (
    Path(os.environ["ARGUS_DATA_DIR"]) / "uploads"
    if os.environ.get("ARGUS_DATA_DIR")
    else Path(__file__).resolve().parents[2] / "data" / "uploads"
)


def detect_crypto_network(value: str) -> str | None:
    v = value.strip()
    if ETH_RE.fullmatch(v):
        return "ethereum"
    if BTC_RE.fullmatch(v):
        return "bitcoin"
    if LTC_RE.fullmatch(v):
        return "litecoin"
    if DOGE_RE.fullmatch(v):
        return "dogecoin"
    if SOL_RE.fullmatch(v) and len(v) >= 32 and any(c.isdigit() for c in v) and any(c.isupper() for c in v):
        return "solana"
    return None


def _hash_algorithm(value: str) -> str | None:
    cleaned = value.strip().lower()
    if MD5_RE.fullmatch(cleaned):
        return "md5"
    if SHA1_RE.fullmatch(cleaned):
        return "sha1"
    if SHA256_RE.fullmatch(cleaned):
        return "sha256"
    return None


def parse_universal_target(raw_value: str) -> dict:
    """Universal OSINT indicator parser with candidate disambiguation and normalization."""
    value = raw_value.strip()
    if not value:
        raise ValueError("Enter a target indicator to detect.")

    candidates: list[dict] = []

    if UPLOAD_REF_RE.fullmatch(value):
        norm = normalize_target("image", value)
        return {
            "target_type": "image",
            "normalized": norm,
            "candidates": [{"target_type": "image", "normalized": norm, "confidence": 1.0, "reason": "Uploaded local image reference"}],
            "ambiguous": False,
            "interpretation": "Uploaded image artifact",
        }

    if value.lower().startswith(("http://", "https://")):
        if IMAGE_EXT_RE.search(value):
            norm_img = normalize_target("image", value)
            norm_url = normalize_target("url", value)
            return {
                "target_type": "image",
                "normalized": norm_img,
                "candidates": [
                    {"target_type": "image", "normalized": norm_img, "confidence": 0.9, "reason": "URL ends with an image file extension"},
                    {"target_type": "url", "normalized": norm_url, "confidence": 0.75, "reason": "Full HTTP(S) web resource URL"},
                ],
                "ambiguous": True,
                "interpretation": "Public image URL (can also be investigated as a web URL)",
            }
        norm_url = normalize_target("url", value)
        parts = urlsplit(norm_url)
        host = (parts.hostname or "").strip("[]")
        candidates = [{"target_type": "url", "normalized": norm_url, "confidence": 0.95, "reason": "Absolute HTTP(S) URL"}]
        try:
            dom = normalize_target("domain", host)
            candidates.append({"target_type": "domain", "normalized": dom, "confidence": 0.75, "reason": "Host domain extracted from URL"})
        except ValueError:
            pass
        return {
            "target_type": "url",
            "normalized": norm_url,
            "candidates": candidates,
            "ambiguous": len(candidates) > 1,
            "interpretation": f"Public URL targeting host {host}",
        }

    try:
        ip_norm = normalize_target("ip", value)
        return {
            "target_type": "ip",
            "normalized": ip_norm,
            "candidates": [{"target_type": "ip", "normalized": ip_norm, "confidence": 1.0, "reason": "Globally routable IP address"}],
            "ambiguous": False,
            "interpretation": "Public IP address",
        }
    except ValueError:
        pass

    if value.lower().startswith("sha256:") or (":" in value and CERT_FINGERPRINT_RE.fullmatch(value)):
        cert_norm = normalize_target("cert", value)
        return {
            "target_type": "cert",
            "normalized": cert_norm,
            "candidates": [{"target_type": "cert", "normalized": cert_norm, "confidence": 0.96, "reason": "TLS certificate SHA-256 fingerprint"}],
            "ambiguous": False,
            "interpretation": "TLS certificate SHA-256 fingerprint",
        }

    if GAIA_ID_RE.fullmatch(value):
        gaia_norm = normalize_target("gaia", value)
        return {
            "target_type": "gaia",
            "normalized": gaia_norm,
            "candidates": [{"target_type": "gaia", "normalized": gaia_norm, "confidence": 0.96, "reason": "Numeric 18-22 digit Google Account GAIA ID"}],
            "ambiguous": False,
            "interpretation": f"Google Account GAIA ID ({gaia_norm})",
        }

    if value.upper().startswith("AS") and ASN_RE.fullmatch(value):
        asn_norm = normalize_target("asn", value)
        return {
            "target_type": "asn",
            "normalized": asn_norm,
            "candidates": [{"target_type": "asn", "normalized": asn_norm, "confidence": 0.98, "reason": "Autonomous System Number"}],
            "ambiguous": False,
            "interpretation": f"Autonomous System Number {asn_norm}",
        }

    hash_algo = _hash_algorithm(value)
    if hash_algo:
        norm_hash = normalize_target("hash", value)
        cands = [{"target_type": "hash", "normalized": norm_hash, "confidence": 0.92, "reason": f"{hash_algo.upper()} cryptographic file hash"}]
        if hash_algo == "sha256":
            cands.append({"target_type": "cert", "normalized": norm_hash, "confidence": 0.7, "reason": "64-hex SHA-256 TLS certificate fingerprint"})
        return {
            "target_type": "hash",
            "normalized": norm_hash,
            "hash_algorithm": hash_algo,
            "candidates": cands,
            "ambiguous": len(cands) > 1,
            "interpretation": f"{hash_algo.upper()} indicator",
        }

    if "@" in value and not value.startswith("@"):
        email_norm = normalize_target("email", value)
        return {
            "target_type": "email",
            "normalized": email_norm,
            "candidates": [{"target_type": "email", "normalized": email_norm, "confidence": 0.99, "reason": "Email syntax"}],
            "ambiguous": False,
            "interpretation": "Email address (requires authorization confirmation)",
        }

    crypto_net = detect_crypto_network(value)
    if crypto_net:
        crypto_norm = normalize_target("crypto", value)
        return {
            "target_type": "crypto",
            "normalized": crypto_norm,
            "network": crypto_net,
            "candidates": [{"target_type": "crypto", "normalized": crypto_norm, "confidence": 0.95, "reason": f"{crypto_net.title()} public address"}],
            "ambiguous": False,
            "interpretation": f"{crypto_net.title()} blockchain address",
        }

    if value.startswith("+") or (sum(ch.isdigit() for ch in value) >= 7 and re.fullmatch(r"[\d\s().+-]+", value)):
        try:
            phone_norm = normalize_target("phone", value)
            return {
                "target_type": "phone",
                "normalized": phone_norm,
                "candidates": [{"target_type": "phone", "normalized": phone_norm, "confidence": 0.94, "reason": "E.164 international phone number"}],
                "ambiguous": False,
                "interpretation": "International phone number",
            }
        except ValueError:
            pass

    if "." in value and not value.startswith("@") and " " not in value:
        try:
            dom_norm = normalize_target("domain", value)
            return {
                "target_type": "domain",
                "normalized": dom_norm,
                "candidates": [{"target_type": "domain", "normalized": dom_norm, "confidence": 0.96, "reason": "Public fully-qualified domain name"}],
                "ambiguous": False,
                "interpretation": "Public domain / hostname",
            }
        except ValueError:
            pass

    if " " in value and any(ch.isalpha() for ch in value):
        if ORG_SUFFIX_RE.search(value):
            org_norm = normalize_target("organization", value)
            name_norm = normalize_target("name", value)
            return {
                "target_type": "organization",
                "normalized": org_norm,
                "candidates": [
                    {"target_type": "organization", "normalized": org_norm, "confidence": 0.88, "reason": "Contains organizational suffix"},
                    {"target_type": "name", "normalized": name_norm, "confidence": 0.45, "reason": "Multi-word identity name"},
                ],
                "ambiguous": True,
                "interpretation": "Public organization identity",
            }
        name_norm = normalize_target("name", value)
        org_norm = normalize_target("organization", value)
        return {
            "target_type": "name",
            "normalized": name_norm,
            "candidates": [
                {"target_type": "name", "normalized": name_norm, "confidence": 0.72, "reason": "Multi-word person or alias name"},
                {"target_type": "organization", "normalized": org_norm, "confidence": 0.55, "reason": "Public organization or project name"},
            ],
            "ambiguous": True,
            "interpretation": "Multi-word name (could represent a person or organization)",
        }

    uname_norm = normalize_target("username", value)
    return {
        "target_type": "username",
        "normalized": uname_norm,
        "candidates": [
            {"target_type": "username", "normalized": uname_norm, "confidence": 0.82, "reason": "Handle / username syntax"},
            {"target_type": "organization", "normalized": uname_norm, "confidence": 0.4, "reason": "Single-token organization or package publisher"},
        ],
        "ambiguous": not value.startswith("@"),
        "interpretation": f"Public handle / username @{uname_norm}",
    }


def detect_target_type(raw_value: str) -> dict:
    """Backward-compatible wrapper returning primary target_type and normalized indicator."""
    parsed = parse_universal_target(raw_value)
    out = {"target_type": parsed["target_type"], "normalized": parsed["normalized"]}
    if "network" in parsed:
        out["network"] = parsed["network"]
    return out


def _validate_public_http_url(value: str, label: str = "URL") -> str:
    parts = urlsplit(value)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise ValueError(f"Provide a valid absolute http(s):// public {label}.")
    if parts.username or parts.password:
        raise ValueError(f"Credentials in {label}s are not permitted.")
    if parts.port and parts.port not in {80, 443}:
        raise ValueError(f"Only standard HTTP/HTTPS ports (80/443) are permitted for {label}s.")
    host = parts.hostname.strip("[]")
    try:
        normalize_target("ip", host)
    except ValueError:
        normalize_target("domain", host)
    return value


def resolve_target_input(target_type: str, value: str) -> tuple[str, str]:
    """Normalize user input while safely unwrapping scheme/trailing slash or promoting path URLs when Domain is selected."""
    raw = value.strip()
    try:
        return target_type, normalize_target(target_type, raw)
    except ValueError as orig_err:
        if target_type == "domain":
            if "@" in raw and "://" not in raw:
                raise ValueError("This looks like an email or credentials — switch Target type to Email, or enter a hostname without '@'.") from orig_err
            candidate = raw if "://" in raw else f"https://{raw.lstrip('/')}"
            parts = urlsplit(candidate)
            if parts.username or parts.password:
                raise ValueError("Credentials in hostnames/URLs (user:pass@host) are not permitted.") from orig_err
            if parts.port and parts.port not in {80, 443}:
                raise ValueError("Non-standard ports in domain targets are not supported; enter hostname only (without :port).") from orig_err
            host = (parts.hostname or "").strip("[]")
            if host and parts.scheme in {"http", "https"}:
                has_path = bool((parts.path and parts.path != "/") or parts.query or parts.fragment)
                if has_path:
                    validated = _validate_public_http_url(candidate, "URL")
                    return "url", validated
                return "domain", normalize_target("domain", host)
        raise orig_err


def normalize_target(target_type: str, value: str) -> str:
    value = value.strip()
    if target_type == "domain":
        if any(char in value for char in "/\\@:#") or value.startswith("."):
            raise ValueError("Enter a hostname only, without scheme, path, port or credentials.")
        try:
            value = value.rstrip(".").encode("idna").decode("ascii").lower()
        except UnicodeError as exc:
            raise ValueError("Domain name is not valid IDN/ASCII.") from exc
        if not DOMAIN_RE.fullmatch(value) or value.endswith((".local", ".internal", ".localhost", ".test")):
            raise ValueError("Enter a valid public fully-qualified domain name.")
        return value
    if target_type == "ip":
        try:
            parsed = ipaddress.ip_address(value)
        except ValueError as exc:
            raise ValueError("Enter a single public IPv4 or IPv6 address (CIDR ranges are not supported).") from exc
        if not parsed.is_global:
            raise ValueError("Only globally routable public IP addresses are accepted.")
        return str(parsed)
    if target_type == "url":
        return _validate_public_http_url(value, "URL")
    if target_type == "email":
        if not EMAIL_RE.fullmatch(value):
            raise ValueError("Enter a syntactically valid email address.")
        local, domain = value.rsplit("@", 1)
        normalized_domain = normalize_target("domain", domain)
        return f"{local}@{normalized_domain}"
    if target_type == "username":
        cleaned = value.lstrip("@").strip()
        if len(cleaned) < 2 or len(cleaned) > 64 or not USERNAME_RE.fullmatch(cleaned):
            raise ValueError("Enter a valid username/handle (2-64 chars: letters, digits, '.', '_', '-').")
        return cleaned
    if target_type in {"name", "organization"}:
        cleaned = re.sub(r"\s+", " ", value).strip()
        if len(cleaned) < 2 or len(cleaned) > 120 or not any(ch.isalpha() for ch in cleaned):
            raise ValueError(f"Enter a valid {target_type} name (2-120 characters).")
        return cleaned
    if target_type == "phone":
        cleaned = re.sub(r"[\s().-]+", "", value)
        if not cleaned.startswith("+"):
            cleaned = "+" + cleaned
        try:
            parsed = phonenumbers.parse(cleaned, None)
        except phonenumbers.NumberParseException as exc:
            raise ValueError("Enter an international phone number in E.164 format (e.g. +14155552671).") from exc
        if not phonenumbers.is_possible_number(parsed) or not phonenumbers.is_valid_number(parsed):
            raise ValueError("Phone number is not a valid international number.")
        return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
    if target_type == "crypto":
        network = detect_crypto_network(value)
        if not network:
            raise ValueError("Enter a valid Bitcoin, Ethereum (0x...), Litecoin, Dogecoin, or Solana address.")
        return value.lower() if network == "ethereum" else value
    if target_type == "hash":
        algo = _hash_algorithm(value)
        if not algo:
            raise ValueError("Enter a valid MD5 (32 hex), SHA-1 (40 hex), or SHA-256 (64 hex) hash.")
        return value.lower()
    if target_type == "cert":
        cleaned = value.strip()
        if cleaned.lower().startswith("sha256:"):
            cleaned = cleaned[7:]
        cleaned = cleaned.replace(":", "").lower()
        if not SHA256_RE.fullmatch(cleaned):
            raise ValueError("Enter a valid SHA-256 certificate fingerprint (64 hex characters).")
        return cleaned
    if target_type == "asn":
        match = ASN_RE.fullmatch(value)
        if not match:
            raise ValueError("Enter a valid Autonomous System Number (e.g. AS13335).")
        num = int(match.group(1))
        if num <= 0 or num > 4_294_967_295:
            raise ValueError("ASN must be between 1 and 4294967295.")
        return f"AS{num}"
    if target_type == "gaia":
        match = GAIA_ID_RE.fullmatch(value)
        if not match:
            raise ValueError("Enter a valid 18-22 digit Google GAIA ID (e.g. 109876543210987654321 or gaia:109876543210987654321).")
        return match.group(1)
    if target_type == "image":
        match = UPLOAD_REF_RE.fullmatch(value)
        if match:
            filename = match.group(1)
            if not (UPLOADS_DIR / filename).is_file():
                raise ValueError("Uploaded image file was not found. Please upload the image again.")
            return value
        return _validate_public_http_url(value, "image URL")
    raise ValueError("Unsupported target type.")
