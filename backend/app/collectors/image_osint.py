import hashlib
import io
import re
from urllib.parse import quote
from PIL import ExifTags, Image, UnidentifiedImageError
from app.collectors.base import Collector, CollectionResult, entity, evidence
from app.collectors.safe_http import safe_http_get
from app.services.targets import UPLOAD_REF_RE, UPLOADS_DIR

XMP_TAG_PATTERNS: tuple[tuple[str, str], ...] = (
    ("city", r"<(?:photoshop:City|Iptc4xmpCore:City)[^>]*>([^<]+)</"),
    ("state", r"<(?:photoshop:State|Iptc4xmpCore:ProvinceState)[^>]*>([^<]+)</"),
    ("country", r"<(?:photoshop:Country|Iptc4xmpCore:CountryName)[^>]*>([^<]+)</"),
    ("sublocation", r"<Iptc4xmpCore:Location[^>]*>([^<]+)</"),
    ("creator_tool", r"<xmp:CreatorTool[^>]*>([^<]+)</"),
    ("dji_lat", r'(?:drone-dji:GpsLatitude|exif:GPSLatitude)[=>"\'\s]+([-+]?\d+(?:\.\d+)?)'),
    ("dji_lon", r'(?:drone-dji:GpsLongitude|exif:GPSLongitude|drone-dji:GpsLongtitude)[=>"\'\s]+([-+]?\d+(?:\.\d+)?)'),
)


def extract_xmp_forensics(raw: bytes) -> dict[str, str]:
    """Extract embedded XMP / IPTC / DJI location and tool metadata from raw image bytes."""
    snippet = raw[:400_000].decode("latin-1", errors="ignore")
    if "<x:xmpmeta" not in snippet and "xmp" not in snippet.lower() and "iptc" not in snippet.lower():
        return {}
    found: dict[str, str] = {}
    for key, pat in XMP_TAG_PATTERNS:
        m = re.search(pat, snippet, re.I)
        if m:
            val = m.group(1).strip()
            if val:
                found[key] = val[:160]
    return found


def _to_float(val) -> float | None:
    try:
        if isinstance(val, tuple) and len(val) == 2:
            num, den = val
            return float(num) / float(den) if den else None
        return float(val)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _dms_to_decimal(dms, ref: str | None) -> float | None:
    if not isinstance(dms, (list, tuple)) or len(dms) < 3:
        return None
    d = _to_float(dms[0])
    m = _to_float(dms[1])
    s = _to_float(dms[2])
    if d is None or m is None or s is None:
        return None
    coord = d + (m / 60.0) + (s / 3600.0)
    if str(ref or "").upper() in {"S", "W"}:
        coord = -coord
    return round(coord, 6)


def _compute_dhash(img: Image.Image) -> str:
    gray = img.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    pixels = list(gray.get_flattened_data()) if hasattr(gray, "get_flattened_data") else list(gray.getdata())
    bits = 0
    for row in range(8):
        offset = row * 9
        for col in range(8):
            bits = (bits << 1) | (1 if pixels[offset + col] > pixels[offset + col + 1] else 0)
    return f"{bits:016x}"


def _clean_exif_value(value) -> str | int | float | list | None:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace").strip("\x00 ")[:240]
    if isinstance(value, (int, float, str)):
        return value[:300] if isinstance(value, str) else value
    if isinstance(value, (tuple, list)):
        if len(value) == 2 and all(isinstance(x, int) for x in value):
            fval = _to_float(value)
            return round(fval, 6) if fval is not None else str(value)
        return [_clean_exif_value(v) for v in value[:12]]
    fval = _to_float(value)
    return round(fval, 6) if fval is not None else str(value)[:240]


class ImageOSINTCollector(Collector):
    module_id = "image.metadata"
    name = "Image EXIF, GPS & hash forensics"
    description = "Extracts EXIF camera/software tags, GPS coordinates, cryptographic/perceptual hashes and reverse-image search pivots."
    supported_types = ("image",)

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        match = UPLOAD_REF_RE.fullmatch(target)
        if match:
            filename = match.group(1)
            raw = (UPLOADS_DIR / filename).read_bytes()
            source_url = f"/api/v1/media/{filename}"
            is_upload = True
        else:
            status, headers, raw = safe_http_get(target, max_redirects=2, max_bytes=10_000_000)
            if status != 200:
                result.warnings.append(f"Image fetch returned HTTP {status}.")
                return result
            source_url = headers.get("x-argus-final-url", target)
            is_upload = False

        md5_hex = hashlib.md5(raw).hexdigest()
        sha1_hex = hashlib.sha1(raw).hexdigest()
        sha256_hex = hashlib.sha256(raw).hexdigest()

        try:
            with Image.open(io.BytesIO(raw)) as img:
                fmt = img.format or "UNKNOWN"
                width, height = img.size
                mode = img.mode
                frames = getattr(img, "n_frames", 1)
                dhash = _compute_dhash(img)
                exif_obj = img.getexif()
                text_info = {
                    str(k): str(v)[:300]
                    for k, v in (img.info or {}).items()
                    if isinstance(v, (str, int, float)) and k.lower() not in {"icc_profile", "exif"}
                }
        except (UnidentifiedImageError, OSError) as exc:
            result.warnings.append(f"Could not decode image: {exc}")
            return result

        exif_tags: dict[str, object] = {}
        gps_data: dict[str, object] = {}
        if exif_obj:
            for tag_id, val in exif_obj.items():
                name = ExifTags.TAGS.get(tag_id, f"Tag_{tag_id}")
                if name == "GPSInfo":
                    continue
                cleaned = _clean_exif_value(val)
                if cleaned not in (None, ""):
                    exif_tags[str(name)] = cleaned
            # Sub-IFDs (ExifOffset and GPSInfo)
            try:
                exif_ifd = exif_obj.get_ifd(ExifTags.IFD.Exif)
                for tag_id, val in exif_ifd.items():
                    name = ExifTags.TAGS.get(tag_id, f"Exif_{tag_id}")
                    cleaned = _clean_exif_value(val)
                    if cleaned not in (None, ""):
                        exif_tags[str(name)] = cleaned
            except Exception:
                pass
            try:
                gps_ifd = exif_obj.get_ifd(ExifTags.IFD.GPSInfo)
                raw_gps = {ExifTags.GPSTAGS.get(k, str(k)): v for k, v in gps_ifd.items()}
                lat = _dms_to_decimal(raw_gps.get("GPSLatitude"), raw_gps.get("GPSLatitudeRef"))
                lon = _dms_to_decimal(raw_gps.get("GPSLongitude"), raw_gps.get("GPSLongitudeRef"))
                alt = _to_float(raw_gps.get("GPSAltitude"))
                bearing = _to_float(raw_gps.get("GPSImgDirection"))
                h_err = _to_float(raw_gps.get("GPSHPositioningError"))
                if lat is not None and lon is not None:
                    gps_data = {
                        "lat": lat,
                        "lon": lon,
                        "altitude_m": round(alt, 2) if alt is not None else None,
                        "bearing_deg": round(bearing, 1) if bearing is not None else None,
                        "accuracy_m": round(h_err, 2) if h_err is not None else None,
                        "gps_date": str(raw_gps.get("GPSDateStamp") or "")[:32],
                        "osm_url": f"https://www.openstreetmap.org/?mlat={lat}&mlon={lon}#map=16/{lat}/{lon}",
                        "google_maps_url": f"https://maps.google.com/?q={lat},{lon}",
                        "street_view_url": f"https://www.google.com/maps/@?api=1&map_action=pano&viewpoint={lat},{lon}",
                    }
            except Exception:
                pass

        xmp_data = extract_xmp_forensics(raw)
        if not gps_data and xmp_data.get("dji_lat") and xmp_data.get("dji_lon"):
            try:
                lat = round(float(xmp_data["dji_lat"]), 6)
                lon = round(float(xmp_data["dji_lon"]), 6)
                gps_data = {
                    "lat": lat,
                    "lon": lon,
                    "source": "xmp_drone_telemetry",
                    "osm_url": f"https://www.openstreetmap.org/?mlat={lat}&mlon={lon}#map=16/{lat}/{lon}",
                    "google_maps_url": f"https://maps.google.com/?q={lat},{lon}",
                    "street_view_url": f"https://www.google.com/maps/@?api=1&map_action=pano&viewpoint={lat},{lon}",
                }
            except ValueError:
                pass

        reverse_search_links = {
            "lenso_ai": "https://lenso.ai/en",
        }
        if not is_upload:
            q_url = quote(target, safe="")
            reverse_search_links = {
                "google_lens": f"https://lens.google.com/uploadbyurl?url={q_url}",
                "yandex_images": f"https://yandex.com/images/search?rpt=imageview&url={q_url}",
                "tineye": f"https://tineye.com/search?url={q_url}",
                "bing_visual": f"https://www.bing.com/images/search?view=detailv2&iss=sbi&q=imgurl:{q_url}",
                "lenso_ai": "https://lenso.ai/en",
            }

        summary = {
            "format": fmt,
            "width": width,
            "height": height,
            "mode": mode,
            "frames": frames,
            "size_bytes": len(raw),
            "hashes": {"md5": md5_hex, "sha1": sha1_hex, "sha256": sha256_hex, "dhash": dhash},
            "exif": exif_tags,
            "xmp": xmp_data,
            "text_chunks": text_info,
            "gps": gps_data,
            "reverse_search": reverse_search_links,
            "media_url": source_url,
        }

        # Update primary image entity with extracted metadata
        result.entities.append(entity("image", target, f"Image ({fmt} {width}x{height})", summary, 1.0))

        if gps_data.get("lat") is not None and gps_data.get("lon") is not None:
            coord_val = f"{gps_data['lat']}, {gps_data['lon']}"
            result.entities.append(entity("location", coord_val, f"GPS Coordinates ({coord_val})", gps_data, 0.99))
            result.relationships.append({
                "source": target,
                "target": coord_val,
                "type": "photographed_at",
                "explanation": "EXIF GPSInfo metadata embeds these exact latitude/longitude coordinates.",
                "confidence": 0.99,
            })

        make = str(exif_tags.get("Make") or "").strip()
        model = str(exif_tags.get("Model") or "").strip()
        if make or model:
            device_val = f"{make} {model}".strip()
            result.entities.append(entity("device", device_val, "Camera / Capture device", {"make": make, "model": model, "lens": exif_tags.get("LensModel")}, 0.95))
            result.relationships.append({
                "source": target,
                "target": device_val,
                "type": "captured_with",
                "explanation": "EXIF Make/Model metadata records this camera or phone hardware.",
                "confidence": 0.95,
            })

        software = str(exif_tags.get("Software") or text_info.get("Software") or "").strip()
        if software:
            result.entities.append(entity("technology", software, "Image processing software", {"software": software}, 0.9))
            result.relationships.append({
                "source": target,
                "target": software,
                "type": "processed_with",
                "explanation": "Image metadata identifies this firmware or editing software.",
                "confidence": 0.9,
            })

        author = str(exif_tags.get("Artist") or exif_tags.get("Copyright") or text_info.get("Author") or "").strip()
        if author:
            result.entities.append(entity("person", author, "Metadata Author / Copyright", {"artist": exif_tags.get("Artist"), "copyright": exif_tags.get("Copyright")}, 0.85))
            result.relationships.append({
                "source": target,
                "target": author,
                "type": "attributed_to",
                "explanation": "EXIF Artist/Copyright or text metadata names this author or rights holder.",
                "confidence": 0.85,
            })

        result.evidence.append(evidence(
            self.module_id,
            "Image forensics & EXIF parser",
            source_url,
            summary,
            0.99,
        ))
        if not exif_tags and not gps_data:
            result.warnings.append("No EXIF metadata was present in this image (common when stripped by social platforms or screenshots).")
        return result
