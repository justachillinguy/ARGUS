"""Small, offline-only checks for data already in an owned Android case."""
from __future__ import annotations

import hashlib
import io
import ipaddress
import re
from urllib.parse import urlsplit

from fastapi import HTTPException
import phonenumbers
from PIL import Image
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Investigation, UploadedMedia
from app.services.targets import UPLOADS_DIR

_IMAGE_TARGET = re.compile(r"upload://([a-f0-9]{32}\.(?:jpg|jpeg|png|webp|gif|tif|tiff))")
_DIGESTS = {32: "MD5-sized", 40: "SHA-1-sized", 64: "SHA-256-sized"}


def split_web_url(value: str):
    try:
        if any(c.isspace() or c == chr(92) for c in value):
            raise ValueError
        parts = urlsplit(value)
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username is not None:
            raise ValueError
        _ = parts.port
        return parts
    except ValueError:
        raise HTTPException(422, "Enter an HTTP or HTTPS URL without embedded credentials.") from None


def _image(db: Session, item: Investigation) -> dict:
    match = _IMAGE_TARGET.fullmatch(item.target)
    if not match:
        raise HTTPException(422, "Upload an image to this account first. Local analysis never downloads image URLs.")
    filename = match[1]
    if not db.query(UploadedMedia.id).filter_by(filename=filename, owner_id=item.owner_id).first():
        raise HTTPException(404, "Uploaded image not found for this account.")
    try:
        path = (UPLOADS_DIR / filename).resolve()
        if path.parent != UPLOADS_DIR.resolve() or not path.is_file():
            raise OSError
        with path.open("rb") as stream:
            raw = stream.read(settings.max_image_upload_bytes + 1)
        if not raw or len(raw) > settings.max_image_upload_bytes:
            raise ValueError
        with Image.open(io.BytesIO(raw)) as image:
            width, height = image.size
            if width < 1 or height < 1 or width * height > 40_000_000:
                raise ValueError
            return {"Format": image.format, "Width": width, "Height": height,
                    "Bytes": len(raw), "SHA-256": hashlib.sha256(raw).hexdigest()}
    except (OSError, RuntimeError, ValueError, Image.DecompressionBombError):
        raise HTTPException(422, "The stored image is missing, invalid, or exceeds local analysis limits.") from None


def describe(db: Session, item: Investigation) -> tuple[dict, str]:
    kind = item.target_type
    value = item.target
    if kind == "image":
        return _image(db, item), "File properties only. This does not identify a location, person, or image source."
    if kind == "url":
        parts = split_web_url(value)
        return {"Scheme": parts.scheme, "Hostname": parts.hostname,
                "Non-default port supplied": parts.port not in (None, 443 if parts.scheme == "https" else 80),
                "Has query string": bool(parts.query), "Has fragment": bool(parts.fragment)}, "The URL was not opened."
    if kind == "ip":
        try:
            address = ipaddress.ip_address(value)
        except ValueError:
            raise HTTPException(422, "Enter a valid IPv4 or IPv6 address.") from None
        return {"IP version": address.version, "Globally scoped": address.is_global,
                "Loopback": address.is_loopback, "Link-local": address.is_link_local,
                "Multicast": address.is_multicast}, "Address classification only. No host was contacted."
    if kind in {"hash", "cert"}:
        clean = value.replace(":", "") if kind == "cert" else value
        fingerprint = bool(re.fullmatch(r"[a-fA-F0-9]+", clean))
        bits = 4 * len(clean) if fingerprint else 0
        digest = _DIGESTS.get(len(clean), "Unrecognized length") if fingerprint else "Not hexadecimal"
        return {"Format": digest, "Bits": bits}, "Format does not establish an algorithm, match a file or certificate, or determine reputation."
    if kind == "asn":
        match = re.fullmatch(r"(?:AS)?([0-9]{1,10})", value, re.I)
        number = int(match[1]) if match else 0
        if not 0 < number <= 4294967295:
            raise HTTPException(422, "Enter an autonomous system number in AS123 format.")
        return {"ASN": number, "Private-use range": 64512 <= number <= 65534 or 4200000000 <= number <= 4294967294}, "Range classification only. No registry or routing data was queried."
    if kind == "domain":
        return {"Labels": len(value.rstrip(".").split(".")), "Has trailing root dot": value.endswith(".")}, "Domain structure only. Use public DNS separately to look up live records."
    if kind == "email":
        local, sep, domain = value.rpartition("@")
        return {"Has local and domain parts": bool(local and sep and domain)}, "No mailbox, breach, or account lookup was performed."
    if kind == "phone":
        try:
            number = phonenumbers.parse(value, None)
        except phonenumbers.NumberParseException:
            raise HTTPException(422, "Enter an international phone number.") from None
        return {"Country calling code": number.country_code,
                "Numbering plan region": phonenumbers.region_code_for_number(number) or "Unknown",
                "Valid numbering-plan pattern": phonenumbers.is_valid_number(number)}, (
                    "Based on offline numbering-plan data, not the subscriber, current carrier, or location."
                )
    if kind == "gaia":
        return {"Matches numeric shape": bool(re.fullmatch(r"[0-9]{18,22}", value))}, "Format alone cannot establish that the account or identifier exists."
    if kind == "crypto":
        address_shape = "Hexadecimal, EVM-style" if re.fullmatch(r"0x[a-fA-F0-9]{40}", value) else "Other"
        return {"Address shape": address_shape, "Characters": len(value)}, "Shape alone cannot verify the chain, account, owner, or balance."
    return {"Characters": len(value), "Words": len(value.split())}, "This is a review of supplied case data, not an external identity search."
