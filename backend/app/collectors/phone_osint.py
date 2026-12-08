import html
import re
from urllib.parse import quote, unquote, urlsplit
import phonenumbers
from phonenumbers import PhoneNumberFormat, PhoneNumberType, carrier, geocoder, timezone
from app.collectors.base import Collector, CollectionResult, entity, evidence
from app.collectors.safe_http import SafeFetchError, safe_http_get

DDG_LINK_RE = re.compile(r'class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.I | re.S)
LINE_TYPE_LABELS = {
    PhoneNumberType.MOBILE: "mobile",
    PhoneNumberType.FIXED_LINE: "fixed_line",
    PhoneNumberType.FIXED_LINE_OR_MOBILE: "fixed_or_mobile",
    PhoneNumberType.TOLL_FREE: "toll_free",
    PhoneNumberType.PREMIUM_RATE: "premium_rate",
    PhoneNumberType.SHARED_COST: "shared_cost",
    PhoneNumberType.VOIP: "voip",
    PhoneNumberType.PERSONAL_NUMBER: "personal_number",
    PhoneNumberType.PAGER: "pager",
    PhoneNumberType.UAN: "uan",
    PhoneNumberType.VOICEMAIL: "voicemail",
}


class PhoneIntelCollector(Collector):
    module_id = "phone.intel"
    name = "Phone carrier, geo & public mentions"
    description = "Parses international numbering plan metadata (country, region, carrier, line type, timezones), messaging pivots and public web mentions."
    supported_types = ("phone",)

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        parsed = phonenumbers.parse(target, None)
        e164 = phonenumbers.format_number(parsed, PhoneNumberFormat.E164)
        intl = phonenumbers.format_number(parsed, PhoneNumberFormat.INTERNATIONAL)
        national = phonenumbers.format_number(parsed, PhoneNumberFormat.NATIONAL)
        digits = e164.lstrip("+")

        region_code = phonenumbers.region_code_for_number(parsed) or ""
        geo_desc = geocoder.description_for_number(parsed, "en") or ""
        carrier_name = carrier.name_for_number(parsed, "en") or ""
        tz_list = list(timezone.time_zones_for_number(parsed) or [])
        num_type = LINE_TYPE_LABELS.get(phonenumbers.number_type(parsed), "unknown")

        search_query = f'"{e164}" OR "{national}"'
        messaging_pivots = {
            "whatsapp": f"https://wa.me/{digits}",
            "telegram": f"https://t.me/+{digits}",
            "viber": f"viber://chat?number=%2B{digits}",
            "google_dork": f"https://www.google.com/search?q={quote(search_query)}",
        }

        if geo_desc or region_code:
            region_label = f"{geo_desc} ({region_code})".strip() if geo_desc and region_code else (geo_desc or region_code)
            result.entities.append(entity(
                "numbering_region", region_label, "Numbering-plan region",
                {"region_code": region_code, "timezones": tz_list, "source": "libphonenumber"}, 0.72,
            ))
            result.relationships.append({
                "source": target,
                "target": region_label,
                "type": "numbering_plan_region",
                "explanation": "The public numbering-plan metadata associates this number range with a broad numbering region. It does not establish the subscriber's identity, residence, country of service, or current location.",
                "confidence": 0.72,
            })

        if carrier_name:
            result.entities.append(entity(
                "organization", carrier_name, "Numbering-plan carrier metadata",
                {"line_type": num_type, "source": "libphonenumber", "current_carrier_verified": False}, 0.55,
            ))
            result.relationships.append({
                "source": target,
                "target": carrier_name,
                "type": "numbering_plan_carrier_metadata",
                "explanation": "This is original carrier metadata associated with the number range; number portability and stale numbering-plan data may make it differ from the current carrier.",
                "confidence": 0.55,
            })

        # Public web mentions via DuckDuckGo HTML
        mentions: list[dict] = []
        q = f'"{e164}" OR "{intl}"'
        try:
            st, _, body = safe_http_get(f"https://html.duckduckgo.com/html/?q={quote(q)}", {"User-Agent": "Mozilla/5.0 (compatible; ARGUS-OSINT/0.4)"}, max_redirects=2)
            if st == 200:
                text = body.decode("utf-8", errors="replace")
                for raw_href, raw_title in DDG_LINK_RE.findall(text)[:10]:
                    cleaned_href = html.unescape(raw_href)
                    if "uddg=" in cleaned_href:
                        for part in cleaned_href.split("?", 1)[-1].split("&"):
                            if part.startswith("uddg="):
                                cleaned_href = unquote(part[5:])
                                break
                    title = re.sub(r"<[^>]+>", "", html.unescape(raw_title)).strip()[:140]
                    if cleaned_href.startswith(("http://", "https://")):
                        host = (urlsplit(cleaned_href).hostname or "").lower().removeprefix("www.")
                        mentions.append({"title": title, "url": cleaned_href, "host": host})
                        if host and "." in host:
                            result.entities.append(entity("domain", host, f"Phone web mention ({host})", {"url": cleaned_href, "title": title}, 0.72))
                            result.relationships.append({
                                "source": target,
                                "target": host,
                                "type": "mentioned_on_web",
                                "explanation": f"Public web search matched this phone number on '{title}'.",
                                "confidence": 0.72,
                            })
        except SafeFetchError:
            pass

        summary = {
            "e164": e164,
            "international": intl,
            "national": national,
            "country_code": parsed.country_code,
            "region_code": region_code,
            "numbering_region": geo_desc,
            "numbering_region_is_subscriber_location": False,
            "carrier_original_metadata": carrier_name,
            "current_carrier_verified": False,
            "line_type": num_type,
            "timezones": tz_list,
            "limitations": [
                "Calling-code and numbering-plan region metadata do not establish a person's identity, residence, country of service, or current location.",
                "Carrier data is numbering-plan metadata and may be stale or inaccurate after number portability.",
            ],
            "messaging_pivots": messaging_pivots,
            "web_mentions": mentions,
        }
        result.evidence.append(evidence(self.module_id, "Phone numbering & public web intelligence", messaging_pivots["google_dork"], summary, 0.92))
        return result
