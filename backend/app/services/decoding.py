"""Encoding, obfuscation, nested transformation, and statistical text analysis engine."""
from __future__ import annotations

import base64
from collections import Counter
import gzip
import html
import math
import re
from typing import Any
from urllib.parse import unquote
import zlib

MAX_DECOMPRESSED_BYTES = 200_000
MAX_TOKEN_CANDIDATES = 40

BASE64_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9+/=_-])[A-Za-z0-9+/_-]{12,}={0,2}(?![A-Za-z0-9+/=_-])")
BASE32_TOKEN_RE = re.compile(r"(?<![A-Z2-7=])[A-Z2-7]{16,}={0,6}(?![A-Z2-7=])")
HEX_TOKEN_RE = re.compile(r"(?:0x)?(?:[0-9a-fA-F]{2}){6,}")
HEX_ESC_RE = re.compile(r"(?:\\x[0-9a-fA-F]{2}){3,}")
UNICODE_ESC_RE = re.compile(r"(?:\\u[0-9a-fA-F]{4}|\\U[0-9a-fA-F]{8})+")
URL_ENC_RE = re.compile(r"%[0-9a-fA-F]{2}")
HTML_ENT_RE = re.compile(r"&(?:#\d{2,6}|#x[0-9a-fA-F]{2,5}|[A-Za-z]{2,10});")
ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff]")
JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")

COMMON_WORDS = frozenset({
    "the", "and", "for", "that", "with", "this", "from", "http", "https", "com", "org", "net",
    "user", "email", "name", "admin", "login", "profile", "account", "app", "play", "google",
    "github", "token", "key", "secret", "data", "info", "url", "domain", "server", "api",
    "password", "hello", "world", "test", "developer", "android", "package", "games", "flag",
})
LEET_MAP = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})


def _shannon_entropy(text: str) -> float:
    if not text:
        return 0.0
    counts = Counter(text)
    length = len(text)
    return round(-sum((c / length) * math.log2(c / length) for c in counts.values()), 4)


def _printable_ratio(text: str) -> float:
    if not text:
        return 0.0
    ok = sum(1 for ch in text if ch.isprintable() or ch in "\r\n\t")
    return ok / len(text)


def _readability_score(text: str) -> float:
    if not text:
        return 0.0
    pr = _printable_ratio(text)
    if pr < 0.85:
        return 0.0
    low = text.lower()
    words = re.findall(r"[a-z]{2,}", low)
    if not words:
        alpha_ratio = sum(1 for c in text if c.isalpha()) / max(1, len(text))
        return round(0.35 * alpha_ratio * pr, 3)
    hits = sum(1 for w in words if w in COMMON_WORDS)
    vowel_words = sum(1 for w in words if any(v in w for v in "aeiouy"))
    vowel_ratio = vowel_words / len(words)
    url_bonus = 0.25 if ("http://" in low or "https://" in low or "@" in low or "." in low) else 0.0
    hit_ratio = min(1.0, hits / max(2, len(words) * 0.45))
    score = 0.35 * pr + 0.30 * vowel_ratio + 0.35 * hit_ratio + url_bonus
    return round(min(0.99, score), 3)


def compute_text_statistics(text: str) -> dict[str, Any]:
    """Compute entropy, character/word frequencies, repeated sequences, and structural signatures."""
    total = len(text)
    if total == 0:
        return {"length": 0, "entropy": 0.0, "distribution": {}, "top_chars": [], "top_words": [], "repeated_sequences": [], "signatures": []}

    alpha = sum(1 for c in text if c.isalpha())
    digit = sum(1 for c in text if c.isdigit())
    space = sum(1 for c in text if c.isspace())
    non_ascii = sum(1 for c in text if ord(c) > 127)
    ctrl = sum(1 for c in text if ord(c) < 32 and c not in "\r\n\t")
    punct = total - alpha - digit - space - ctrl

    char_counts = Counter(c for c in text if not c.isspace())
    words = re.findall(r"[A-Za-z0-9_.-]{2,}", text.lower())
    word_counts = Counter(words)

    # Repeated 4-char..8-char n-gram sequences
    rep_counts: Counter[str] = Counter()
    sample = text[:8000]
    for n in (4, 6):
        for i in range(0, max(0, len(sample) - n + 1)):
            seg = sample[i:i + n]
            if seg.strip() and len(set(seg)) > 1:
                rep_counts[seg] += 1
    repeated = [{"sequence": seq, "count": cnt} for seq, cnt in rep_counts.most_common(12) if cnt >= 2]

    signatures: list[str] = []
    if JWT_RE.search(text):
        signatures.append("jwt_token")
    if "BEGIN PGP" in text or "BEGIN RSA" in text or "BEGIN CERTIFICATE" in text:
        signatures.append("pem_armored_block")
    if URL_ENC_RE.search(text):
        signatures.append("percent_url_encoding")
    if HTML_ENT_RE.search(text):
        signatures.append("html_entities")
    if UNICODE_ESC_RE.search(text):
        signatures.append("unicode_escape_sequences")
    if HEX_ESC_RE.search(text):
        signatures.append("hex_escape_sequences")
    if ZERO_WIDTH_RE.search(text):
        signatures.append("zero_width_obfuscation")
    if re.search(r"\b[0-9a-f]{64}\b", text, re.I):
        signatures.append("sha256_like_hex")
    if re.search(r"\b[0-9a-f]{32}\b", text, re.I):
        signatures.append("md5_or_uuid_like_hex")

    return {
        "length": total,
        "entropy": _shannon_entropy(text),
        "printable_ratio": round(_printable_ratio(text), 4),
        "distribution": {
            "alpha_pct": round(alpha * 100 / total, 2),
            "digit_pct": round(digit * 100 / total, 2),
            "space_pct": round(space * 100 / total, 2),
            "punct_pct": round(punct * 100 / total, 2),
            "non_ascii_pct": round(non_ascii * 100 / total, 2),
        },
        "top_chars": [{"char": ch, "count": cnt} for ch, cnt in char_counts.most_common(10)],
        "top_words": [{"word": w, "count": cnt} for w, cnt in word_counts.most_common(12)],
        "repeated_sequences": repeated[:8],
        "signatures": signatures,
    }


def _caesar_shift(text: str, shift: int) -> str:
    out: list[str] = []
    for ch in text:
        if "a" <= ch <= "z":
            out.append(chr((ord(ch) - 97 - shift) % 26 + 97))
        elif "A" <= ch <= "Z":
            out.append(chr((ord(ch) - 65 - shift) % 26 + 65))
        else:
            out.append(ch)
    return "".join(out)


def _try_decompress(raw_bytes: bytes) -> tuple[str, str] | None:
    if len(raw_bytes) < 4:
        return None
    if raw_bytes[:2] == b"\x1f\x8b":
        try:
            dec = gzip.decompress(raw_bytes)
            if len(dec) <= MAX_DECOMPRESSED_BYTES:
                txt = dec.decode("utf-8", errors="replace")
                if _printable_ratio(txt) >= 0.85:
                    return txt, "gzip"
        except Exception:
            return None
    if raw_bytes[:2] in {b"\x78\x9c", b"\x78\xda", b"\x78\x01"}:
        try:
            dec = zlib.decompress(raw_bytes)
            if len(dec) <= MAX_DECOMPRESSED_BYTES:
                txt = dec.decode("utf-8", errors="replace")
                if _printable_ratio(txt) >= 0.85:
                    return txt, "zlib"
        except Exception:
            return None
    return None


def _decode_single_layer(text: str) -> list[dict[str, Any]]:
    """Detect single-step reversible encodings and obfuscation candidates on a text fragment."""
    candidates: list[dict[str, Any]] = []
    stripped = text.strip()
    if len(stripped) < 3:
        return candidates

    # 1. Zero-width character removal (per line so full blobs don't explode BFS)
    for line in text.splitlines():
        if ZERO_WIDTH_RE.search(line):
            cleaned = ZERO_WIDTH_RE.sub("", line).strip()
            candidates.append({
                "original_text": line.strip()[:400],
                "candidate_decoded_text": cleaned,
                "transformation": "zero_width_strip",
                "confidence": 0.96,
                "explanation": "Removed invisible zero-width Unicode formatting characters (U+200B/200C/200D/2060/FEFF).",
                "reversibility": "lossy_normalization",
                "validation_status": "verified_reversible",
            })

    # 2. URL percent-encoding (match individual encoded spans so full blobs don't explode BFS)
    for m in re.finditer(r"[^\s\"'<>]*%[0-9a-fA-F]{2}[^\s\"'<>]*", text):
        frag = m.group(0)
        dec = unquote(frag)
        if dec != frag and _printable_ratio(dec) >= 0.85:
            candidates.append({
                "original_text": frag[:400],
                "candidate_decoded_text": dec,
                "transformation": "url_encoding",
                "confidence": 0.94,
                "explanation": "Decoded RFC 3986 percent-encoded octets (%XX).",
                "reversibility": "reversible",
                "validation_status": "verified_reversible",
            })

    # 3. HTML entities (match entity-bearing lines/fragments)
    for line in text.splitlines():
        if HTML_ENT_RE.search(line):
            dec = html.unescape(line)
            if dec != line:
                candidates.append({
                    "original_text": line.strip()[:400],
                    "candidate_decoded_text": dec.strip(),
                    "transformation": "html_entities",
                    "confidence": 0.94,
                    "explanation": "Decoded named/numeric HTML character entities.",
                    "reversibility": "reversible",
                    "validation_status": "verified_reversible",
                })

    # 4. Unicode & \xXX escape sequences (match escape-bearing spans)
    for m in re.finditer(r"(?:\\u[0-9a-fA-F]{4}|\\U[0-9a-fA-F]{8}|\\x[0-9a-fA-F]{2})+", text):
        frag = m.group(0)
        try:
            dec = bytes(frag, "utf-8").decode("unicode_escape")
        except Exception:
            continue
        if dec != frag and _printable_ratio(dec) >= 0.85:
            candidates.append({
                "original_text": frag[:400],
                "candidate_decoded_text": dec,
                "transformation": "unicode_or_hex_escape",
                "confidence": 0.93,
                "explanation": "Decoded backslash-escaped Unicode/hex character literals.",
                "reversibility": "reversible",
                "validation_status": "verified_reversible",
            })

    # 5. JWT header/payload inspection (standard URL-safe Base64 without verifying signature)
    for m in JWT_RE.finditer(text):
        parts = m.group(0).split(".")
        decoded_parts = []
        for seg in parts[:2]:
            padded = seg + "=" * ((4 - len(seg) % 4) % 4)
            try:
                decoded_parts.append(base64.urlsafe_b64decode(padded).decode("utf-8", errors="replace"))
            except Exception:
                pass
        if decoded_parts:
            candidates.append({
                "original_text": m.group(0)[:400],
                "candidate_decoded_text": " | ".join(decoded_parts),
                "transformation": "jwt_base64url",
                "confidence": 0.97,
                "explanation": "Decoded Base64URL header & claims of a JWT structure (signature not verified).",
                "reversibility": "reversible",
                "validation_status": "verified_reversible",
            })

    # 6. Base64 tokens (standard & URL-safe) + nested gzip/zlib detection
    seen_tokens: set[str] = set()
    for m in BASE64_TOKEN_RE.finditer(text):
        tok = m.group(0)
        if tok in seen_tokens or len(seen_tokens) >= MAX_TOKEN_CANDIDATES:
            continue
        seen_tokens.add(tok)
        # Skip plain lowercase/uppercase words or pure hex strings unless padded
        if re.fullmatch(r"[0-9a-fA-F]+", tok) and len(tok) % 2 == 0 and "=" not in tok:
            continue
        if re.fullmatch(r"[A-Za-z]+", tok) and len(tok) < 16:
            continue
        padded = tok + "=" * ((4 - len(tok) % 4) % 4)
        for decoder, label in ((base64.b64decode, "base64"), (base64.urlsafe_b64decode, "base64url")):
            try:
                raw = decoder(padded, validate=True) if label == "base64" and ("-" not in tok and "_" not in tok) else decoder(padded)
            except Exception:
                continue
            if not raw or len(raw) < 3:
                continue
            comp = _try_decompress(raw)
            if comp:
                txt, cfmt = comp
                candidates.append({
                    "original_text": tok[:400],
                    "candidate_decoded_text": txt,
                    "transformation": f"{label}+{cfmt}",
                    "confidence": 0.96,
                    "explanation": f"Decoded {label} payload containing valid {cfmt} compressed stream.",
                    "reversibility": "reversible",
                    "validation_status": "verified_reversible",
                })
                break
            try:
                txt = raw.decode("utf-8")
            except UnicodeDecodeError:
                continue
            pr = _printable_ratio(txt)
            rd = _readability_score(txt)
            is_hex_stream = len(txt) >= 12 and len(txt) % 2 == 0 and bool(re.fullmatch(r"[0-9a-fA-F]+", txt))
            if pr >= 0.92 and (rd >= 0.35 or "=" in tok or is_hex_stream or any(c in txt for c in ":/@.{}")):
                conf = round(min(0.95, 0.78 if is_hex_stream else (0.65 + rd * 0.3)), 2)
                candidates.append({
                    "original_text": tok[:400],
                    "candidate_decoded_text": txt,
                    "transformation": label,
                    "confidence": conf,
                    "explanation": f"Valid {label} encoding yielding printable UTF-8 text (readability {rd:.2f}).",
                    "reversibility": "reversible",
                    "validation_status": "verified_reversible" if conf >= 0.82 else "plausible_candidate",
                })
                break

    # 7. Base32 tokens
    for m in BASE32_TOKEN_RE.finditer(text):
        tok = m.group(0)
        if tok in seen_tokens:
            continue
        padded = tok + "=" * ((8 - len(tok) % 8) % 8)
        try:
            raw = base64.b32decode(padded, casefold=False)
            txt = raw.decode("utf-8")
            if _printable_ratio(txt) >= 0.92 and len(txt) >= 4:
                rd = _readability_score(txt)
                candidates.append({
                    "original_text": tok[:400],
                    "candidate_decoded_text": txt,
                    "transformation": "base32",
                    "confidence": round(min(0.92, 0.6 + rd * 0.3), 2),
                    "explanation": "Valid RFC 4648 Base32 token yielding printable UTF-8 text.",
                    "reversibility": "reversible",
                    "validation_status": "plausible_candidate" if rd < 0.55 else "verified_reversible",
                })
        except Exception:
            continue

    # 8. Hexadecimal payloads (ignoring standard 32/40/64 cryptographic hashes unless ASCII!)
    for m in HEX_TOKEN_RE.finditer(text):
        tok = m.group(0)
        hex_body = tok[2:] if tok.lower().startswith("0x") else tok
        if len(hex_body) % 2 != 0:
            continue
        try:
            raw = bytes.fromhex(hex_body)
        except ValueError:
            continue
        comp = _try_decompress(raw)
        if comp:
            txt, cfmt = comp
            candidates.append({
                "original_text": tok[:400],
                "candidate_decoded_text": txt,
                "transformation": f"hex+{cfmt}",
                "confidence": 0.95,
                "explanation": f"Decoded hexadecimal stream containing valid {cfmt} compressed data.",
                "reversibility": "reversible",
                "validation_status": "verified_reversible",
            })
            continue
        try:
            txt = raw.decode("utf-8")
        except UnicodeDecodeError:
            continue
        if _printable_ratio(txt) >= 0.95 and len(txt) >= 4:
            rd = _readability_score(txt)
            # Guard against treating random cryptographic hashes as text unless high readability
            is_hash_len = len(hex_body) in {32, 40, 64}
            if is_hash_len and rd < 0.45:
                continue
            conf = round(min(0.94, 0.65 + rd * 0.3), 2)
            candidates.append({
                "original_text": tok[:400],
                "candidate_decoded_text": txt,
                "transformation": "hexadecimal",
                "confidence": conf,
                "explanation": "Even-length hexadecimal bytes decode cleanly to UTF-8 text.",
                "reversibility": "reversible",
                "validation_status": "verified_reversible" if conf >= 0.8 else "plausible_candidate",
            })

    # 9. Reversed string check (on individual lines/tokens up to 500 chars)
    for line in stripped.splitlines()[:15]:
        ln = line.strip()
        if 6 <= len(ln) <= 500:
            rev = ln[::-1]
            orig_rd = _readability_score(ln)
            rev_rd = _readability_score(rev)
            if rev_rd >= max(0.55, orig_rd + 0.18) or (
                re.search(r"https?://", rev, re.I) and not re.search(r"https?://", ln, re.I)
            ):
                candidates.append({
                    "original_text": ln[:400],
                    "candidate_decoded_text": rev,
                    "transformation": "reversed_string",
                    "confidence": round(min(0.9, 0.55 + rev_rd * 0.35), 2),
                    "explanation": f"Reversed string yields substantially stronger readable/URL structure ({rev_rd:.2f} vs {orig_rd:.2f}).",
                    "reversibility": "reversible",
                    "validation_status": "plausible_candidate",
                })

    # 10. ROT13 & Caesar shifts (only when shifted text scores meaningfully higher than original)
    if 6 <= len(stripped) <= 600 and any(c.isalpha() for c in stripped):
        orig_rd = _readability_score(stripped)
        best_shift: tuple[int, str, float] | None = None
        for shift in range(1, 26):
            cand = _caesar_shift(stripped, shift)
            rd = _readability_score(cand)
            if rd >= max(0.58, orig_rd + 0.16):
                if best_shift is None or rd > best_shift[2]:
                    best_shift = (shift, cand, rd)
        if best_shift:
            shift, cand, rd = best_shift
            tname = "rot13" if shift == 13 else f"caesar_shift_{shift}"
            candidates.append({
                "original_text": stripped[:400],
                "candidate_decoded_text": cand,
                "transformation": tname,
                "confidence": round(min(0.86, 0.45 + rd * 0.4), 2),
                "explanation": (
                    f"Caesar shift (-{shift}) improved English/identifier readability from {orig_rd:.2f} to {rd:.2f}. "
                    "Treated as a candidate interpretation requiring analyst review."
                ),
                "reversibility": "reversible",
                "validation_status": "plausible_candidate" if rd >= 0.72 else "low_confidence_statistical",
            })

    # 11. Common leetspeak / character substitution normalization on short suspicious tokens
    for tok in re.findall(r"\b[A-Za-z0-9@$]{4,40}\b", stripped)[:20]:
        if any(c in tok for c in "013457@$") and any(c.isalpha() for c in tok):
            norm_leet = tok.lower().translate(LEET_MAP)
            if norm_leet != tok.lower() and norm_leet in COMMON_WORDS:
                candidates.append({
                    "original_text": tok,
                    "candidate_decoded_text": norm_leet,
                    "transformation": "character_substitution_leet",
                    "confidence": 0.68,
                    "explanation": f"Leetspeak digit/symbol substitution '{tok}' maps to known word '{norm_leet}'.",
                    "reversibility": "non_unique_normalization",
                    "validation_status": "plausible_candidate",
                })

    return candidates


def analyze_encodings_and_obfuscation(text: str, *, max_depth: int = 3) -> dict[str, Any]:
    """Run statistical analysis and bounded nested multi-candidate encoding/obfuscation detection."""
    stats = compute_text_statistics(text)
    all_candidates: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()

    frontier: list[tuple[str, list[str], int]] = [(text, [], 1)]
    seen_decoded_outputs: set[str] = set()
    while frontier:
        cur_text, chain, depth = frontier.pop(0)
        if depth > max_depth:
            continue
        layer_hits = _decode_single_layer(cur_text)
        for hit in layer_hits:
            dec = hit["candidate_decoded_text"]
            new_chain = [*chain, hit["transformation"]]
            dedup_key = (hit["transformation"], dec[:200])
            if dedup_key in seen_pairs:
                continue
            seen_pairs.add(dedup_key)
            entry = {
                **hit,
                "transformation_chain": new_chain,
                "layer_depth": depth,
            }
            all_candidates.append(entry)
            if depth < max_depth and len(dec) >= 4 and dec != cur_text and dec[:200] not in seen_decoded_outputs and len(all_candidates) < 60:
                seen_decoded_outputs.add(dec[:200])
                frontier.append((dec, new_chain, depth + 1))

    all_candidates.sort(key=lambda c: (-float(c["confidence"]), int(c["layer_depth"])))
    decoded_layers = [
        {"layer_depth": c["layer_depth"], "chain": c["transformation_chain"], "decoded_text": c["candidate_decoded_text"]}
        for c in all_candidates[:15]
    ]
    return {
        "statistics": stats,
        "candidates_count": len(all_candidates),
        "candidates": all_candidates[:40],
        "decoded_layers": decoded_layers,
        "has_nested_encoding": any(c["layer_depth"] > 1 for c in all_candidates),
    }
