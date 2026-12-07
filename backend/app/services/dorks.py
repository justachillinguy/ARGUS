"""GHDB (Google Hacking Database) Dorks Library, Dynamic Query Compiler & Passive OSINT Search."""
from __future__ import annotations

import html
import re
from typing import Any
from urllib.parse import quote, unquote, urlsplit

from app.collectors.safe_http import SafeFetchError, safe_http_get

DDG_LINK_RE = re.compile(r'class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.I | re.S)


def _d(
    dork_id: str,
    category: str,
    title: str,
    template: str,
    description: str,
    *,
    severity: str = "medium",
    target_types: tuple[str, ...] = ("domain", "organization"),
) -> dict[str, Any]:
    return {
        "id": dork_id,
        "category": category,
        "title": title,
        "template": template,
        "description": description,
        "severity": severity,
        "target_types": list(target_types),
    }


GHDB_DORKS: list[dict[str, Any]] = [
    # --- Footholds & Setup Pages ---
    _d("ghdb-01", "Footholds", "Exposed setup / install wizards", 'site:{domain} (inurl:install OR inurl:setup OR inurl:wizard) -github', "Detects leftover application installation or setup endpoints.", severity="high"),
    _d("ghdb-02", "Footholds", "phpMyAdmin / DB admin footholds", 'site:{domain} (intitle:"phpMyAdmin" OR inurl:phpmyadmin OR inurl:adminer)', "Surfaces exposed database management panels.", severity="high"),
    _d("ghdb-03", "Footholds", "WordPress / CMS setup & xmlrpc", 'site:{domain} (inurl:wp-admin/install.php OR inurl:xmlrpc.php)', "Finds unconfigured CMS endpoints or XML-RPC interfaces.", severity="medium"),

    # --- Files Containing Usernames & Passwords ---
    _d("ghdb-04", "Files Containing Passwords", "Exposed .env & credential files", 'site:{domain} (filetype:env OR inurl:".env" OR "DB_PASSWORD" OR "SECRET_KEY")', "Searches for indexed environment files and database secrets.", severity="high"),
    _d("ghdb-05", "Files Containing Passwords", "Exposed SSH / private keys", 'site:{domain} ("BEGIN RSA PRIVATE KEY" OR "BEGIN OPENSSH PRIVATE KEY" OR filetype:pem)', "Locates accidentally indexed private key material.", severity="high"),
    _d("ghdb-06", "Files Containing Passwords", "Config backups (wp-config, web.config)", 'site:{domain} (inurl:wp-config OR inurl:config.php.bak OR filetype:bak OR filetype:old)', "Finds exposed backup configuration files.", severity="high"),
    _d("ghdb-07", "Files Containing Usernames", "Usernames, passwd & htpasswd files", 'site:{domain} (inurl:htpasswd OR filetype:csv "username" OR "users.csv")', "Detects indexed user directories or password lists.", severity="high"),
    _d("ghdb-08", "Files Containing Usernames", "Employee / member email lists", 'site:{domain} (filetype:xlsx OR filetype:csv OR filetype:pdf) ("@{domain}" OR "email")', "Locates public spreadsheets or documents listing email addresses.", severity="medium"),

    # --- Sensitive Directories ---
    _d("ghdb-09", "Sensitive Directories", "Open directory listings (Index of /)", 'site:{domain} intitle:"index of /" (backup OR uploads OR config OR logs OR data)', "Finds open web server directory indexes.", severity="high"),
    _d("ghdb-10", "Sensitive Directories", "Exposed .git repository directories", 'site:{domain} intitle:"index of /.git" OR inurl:".git/config"', "Detects publicly browsable .git metadata.", severity="high"),
    _d("ghdb-11", "Sensitive Directories", "Exposed .svn / .hg / backup folders", 'site:{domain} (intitle:"index of /.svn" OR intitle:"index of /backup" OR intitle:"index of /private")', "Finds exposed source-control or backup folders.", severity="medium"),

    # --- Web Server Detection & Cloud Storage ---
    _d("ghdb-12", "Web Server Detection", "Server status & phpinfo pages", 'site:{domain} (intitle:"Apache Status" OR inurl:server-status OR inurl:phpinfo.php)', "Identifies verbose server status or PHP diagnostic pages.", severity="medium"),
    _d("ghdb-13", "Web Server Detection", "Swagger / OpenAPI & GraphQL endpoints", 'site:{domain} (inurl:swagger OR inurl:api-docs OR inurl:graphql OR intitle:"Swagger UI")', "Locates documented REST/GraphQL API specifications.", severity="low"),
    _d("ghdb-14", "Web Server Detection", "Subdomain enumeration via search", 'site:*.{domain} -www.{domain}', "Discovers indexed subdomains for the target domain.", severity="info"),

    # --- Vulnerable Files & Servers ---
    _d("ghdb-15", "Vulnerable Files", "SQL dumps & database exports", 'site:{domain} (filetype:sql OR filetype:sqlite OR filetype:db) ("INSERT INTO" OR "CREATE TABLE")', "Detects indexed SQL database dumps.", severity="high"),
    _d("ghdb-16", "Vulnerable Files", "Debug log files", 'site:{domain} (filetype:log OR inurl:debug.log OR inurl:error.log)', "Surfaces application or server debug log files.", severity="medium"),
    _d("ghdb-17", "Vulnerable Servers", "Jenkins / CI-CD / Docker registries", 'site:{domain} (intitle:"Dashboard [Jenkins]" OR inurl:v2/_catalog OR intitle:"GitLab")', "Identifies exposed CI/CD or container registry interfaces.", severity="medium"),

    # --- Error Messages ---
    _d("ghdb-18", "Error Messages", "SQL & database syntax errors", 'site:{domain} ("SQL syntax" OR "mysql_fetch" OR "ORA-" OR "PostgreSQL query failed")', "Finds indexed pages leaking database error messages.", severity="medium"),
    _d("ghdb-19", "Error Messages", "Framework stack traces (Python/Java/.NET)", 'site:{domain} ("Traceback (most recent call last)" OR "Exception in thread" OR "Server Error in")', "Detects unhandled stack traces exposing file paths or versions.", severity="medium"),

    # --- Files Containing Juicy Info ---
    _d("ghdb-20", "Files Containing Juicy Info", "Internal / confidential documents", 'site:{domain} (filetype:pdf OR filetype:docx OR filetype:pptx) ("confidential" OR "internal use only" OR "not for distribution")', "Finds documents marked internal or confidential.", severity="medium"),
    _d("ghdb-21", "Files Containing Juicy Info", "JSON / YAML configuration & manifests", 'site:{domain} (filetype:json OR filetype:yaml OR filetype:yml) (api OR token OR endpoint OR secret)', "Locates public JSON/YAML config manifests.", severity="medium"),
    _d("ghdb-22", "Files Containing Juicy Info", "Android Digital Asset Links & security.txt", 'site:{domain} (inurl:assetlinks.json OR inurl:security.txt OR inurl:robots.txt)', "Inspects domain app-linking and security policy manifests.", severity="info"),

    # --- Network or Vulnerability Data & Login Portals ---
    _d("ghdb-23", "Network or Vulnerability Data", "Scan reports & network diagrams", 'site:{domain} (filetype:pdf OR filetype:xml) ("nmap" OR "nessus" OR "vulnerability report" OR "network topology")', "Searches for indexed vulnerability scan or network documentation.", severity="high"),
    _d("ghdb-24", "Pages Containing Login Portals", "Admin, SSO & VPN login portals", 'site:{domain} (inurl:admin OR inurl:login OR inurl:sso OR inurl:portal OR intitle:"Sign In")', "Maps authentication and administrative entrypoints.", severity="info"),
    _d("ghdb-25", "Pages Containing Login Portals", "Monitoring & observability dashboards", 'site:{domain} (intitle:"Grafana" OR intitle:"Kibana" OR intitle:"Prometheus" OR intitle:"SonarQube")', "Locates monitoring dashboards indexed by search engines.", severity="medium"),

    # --- Various Online Devices & Advisories ---
    _d("ghdb-26", "Various Online Devices", "Printers, routers & camera interfaces", 'site:{domain} (intitle:"HP LaserJet" OR intitle:"Network Camera" OR inurl:"/cgi-bin/luci")', "Identifies indexed IoT/printer/device web panels.", severity="medium"),
    _d("ghdb-27", "Advisories and Vulnerabilities", "Public CVEs & advisories mentioning target", '"{target}" (CVE-2023 OR CVE-2024 OR CVE-2025 OR CVE-2026 OR "security advisory")', "Finds public vulnerability advisories referencing the target.", severity="info", target_types=("domain", "organization", "name", "app")),

    # --- OSINT: Google Drive, Docs & Play Store (GHunt-complementing!) ---
    _d("ghdb-28", "OSINT: Google Drive, Docs & Play Store", "Public Google Docs / Drive files", 'site:docs.google.com OR site:drive.google.com "{target}"', "Locates publicly indexed Google Docs, Sheets, Slides, or Drive shares mentioning the target.", severity="medium", target_types=("domain", "email", "username", "name", "organization")),
    _d("ghdb-29", "OSINT: Google Drive, Docs & Play Store", "Google Forms & Sites mentions", '(site:forms.gle OR site:docs.google.com/forms OR site:sites.google.com) "{target}"', "Finds public Google Forms or Google Sites tied to the target.", severity="info", target_types=("domain", "email", "username", "name", "organization")),
    _d("ghdb-30", "OSINT: Google Drive, Docs & Play Store", "Google Play Store apps & developer pages", 'site:play.google.com/store "{target}"', "Discovers published Android apps or developer listings on Google Play Store.", severity="info", target_types=("domain", "email", "username", "name", "organization")),
    _d("ghdb-31", "OSINT: Google Drive, Docs & Play Store", "Apple App Store listings", 'site:apps.apple.com "{target}"', "Discovers published iOS/macOS apps on Apple App Store.", severity="info", target_types=("domain", "username", "name", "organization")),

    # --- OSINT: People, Emails & Usernames ---
    _d("ghdb-32", "OSINT: People, Emails & Usernames", "Exact email mentions across the web", '"{target}" -site:{email_domain}', "Finds public web pages, forums, and PDFs referencing this email address.", severity="medium", target_types=("email",)),
    _d("ghdb-33", "OSINT: People, Emails & Usernames", "Email handle / local-part across profiles", '"{handle}" (site:github.com OR site:linkedin.com OR site:reddit.com OR site:x.com)', "Pivots from an email's local-part handle across major networks.", severity="info", target_types=("email", "username")),
    _d("ghdb-34", "OSINT: People, Emails & Usernames", "Username cross-platform footprint", '"{target}" (site:github.com OR site:gitlab.com OR site:steamcommunity.com OR site:twitch.tv OR site:youtube.com)', "Searches developer and gaming indexes for the handle.", severity="info", target_types=("username", "name")),
    _d("ghdb-35", "OSINT: People, Emails & Usernames", "Social network profile index", '"{target}" (site:instagram.com OR site:tiktok.com OR site:facebook.com OR site:linkedin.com/in)', "Surfaces indexed social media profiles matching the name or handle.", severity="info", target_types=("username", "name")),
    _d("ghdb-36", "OSINT: People, Emails & Usernames", "Phone number public mentions", '"{target}" OR "{digits}"', "Locates public directories, contact pages, or classifieds listing the phone number.", severity="medium", target_types=("phone",)),

    # --- OSINT: GitHub, Pastes & Cloud Buckets ---
    _d("ghdb-37", "OSINT: GitHub, Pastes & Cloud Buckets", "GitHub code, gists & commits", '(site:github.com OR site:gist.github.com) "{target}"', "Finds public GitHub repositories, gists, issues, and commit references.", severity="medium", target_types=("domain", "email", "username", "name", "organization", "ip")),
    _d("ghdb-38", "OSINT: GitHub, Pastes & Cloud Buckets", "Paste sites (Pastebin, Rentry, Ghostbin)", '(site:pastebin.com OR site:rentry.co OR site:dpaste.org) "{target}"', "Searches public paste services for mentions or leaks.", severity="high", target_types=("domain", "email", "username", "organization", "ip")),
    _d("ghdb-39", "OSINT: GitHub, Pastes & Cloud Buckets", "Cloud storage buckets (S3, GCS, Azure Blob)", '(site:s3.amazonaws.com OR site:storage.googleapis.com OR site:blob.core.windows.net) "{target}"', "Checks search indexes for public cloud object storage referencing the target.", severity="high", target_types=("domain", "organization", "name")),
    _d("ghdb-40", "OSINT: GitHub, Pastes & Cloud Buckets", "Trello, Notion & Jira public boards", '(site:trello.com OR site:notion.site OR site:atlassian.net) "{target}"', "Locates publicly indexed project boards or docs mentioning the target.", severity="medium", target_types=("domain", "email", "username", "organization")),
    _d("ghdb-41", "OSINT: GitHub, Pastes & Cloud Buckets", "Certificate Transparency & Wayback references", '"{target}" (site:crt.sh OR site:web.archive.org)', "Finds archived snapshots and certificate logs referencing the target.", severity="info", target_types=("domain", "ip", "url")),
]


def ghdb_categories() -> list[str]:
    return sorted({d["category"] for d in GHDB_DORKS})


def _substitutions_for(target: str, target_type: str) -> dict[str, str]:
    clean = target.strip()
    domain = clean
    handle = clean.lstrip("@")
    email_domain = ""
    if "@" in clean:
        handle, email_domain = clean.split("@", 1)
        domain = email_domain
    elif clean.lower().startswith(("http://", "https://")):
        domain = (urlsplit(clean).hostname or clean).lower()
    digits = re.sub(r"\D+", "", clean)
    return {
        "target": clean,
        "domain": domain,
        "handle": handle,
        "email_domain": email_domain or domain,
        "digits": digits or clean,
    }


def compile_dorks_for_target(
    target: str,
    *,
    target_type: str = "domain",
    category: str = "",
    query: str = "",
) -> list[dict[str, Any]]:
    """Compile GHDB & OSINT dork templates for a specific target with search engine URLs."""
    subs = _substitutions_for(target or "example.com", target_type)
    cat_q = category.strip().lower()
    text_q = query.strip().lower()
    compiled: list[dict[str, Any]] = []

    for d in GHDB_DORKS:
        if cat_q and cat_q not in d["category"].lower():
            continue
        if target and target_type and target_type not in d["target_types"]:
            # Still include generic cross-target dorks if user searched specifically
            if not text_q and not cat_q:
                continue
        if text_q:
            hay = f"{d['title']} {d['category']} {d['description']} {d['template']}".lower()
            if text_q not in hay:
                continue

        q_str = d["template"].format(**subs)
        compiled.append({
            "id": d["id"],
            "category": d["category"],
            "title": d["title"],
            "description": d["description"],
            "severity": d["severity"],
            "compiled_query": q_str,
            "google_url": f"https://www.google.com/search?q={quote(q_str)}",
            "duckduckgo_url": f"https://duckduckgo.com/?q={quote(q_str)}",
            "bing_url": f"https://www.bing.com/search?q={quote(q_str)}",
            "github_url": f"https://github.com/search?q={quote(subs['target'])}&type=code",
        })
    return compiled


def build_custom_dork(
    *,
    site: str = "",
    inurl: str = "",
    intitle: str = "",
    intext: str = "",
    filetype: str = "",
    exact: str = "",
    exclude: str = "",
    raw: str = "",
) -> dict[str, str]:
    """Build a structured Google Dork string and search URLs from operator fields."""
    parts: list[str] = []
    if site.strip():
        parts.append(f"site:{site.strip()}")
    if inurl.strip():
        val = inurl.strip()
        parts.append(f'inurl:"{val}"' if " " in val else f"inurl:{val}")
    if intitle.strip():
        val = intitle.strip()
        parts.append(f'intitle:"{val}"' if " " in val else f"intitle:{val}")
    if intext.strip():
        val = intext.strip()
        parts.append(f'intext:"{val}"' if " " in val else f"intext:{val}")
    if filetype.strip():
        parts.append(f"filetype:{filetype.strip().lstrip('.')}")
    if exact.strip():
        parts.append(f'"{exact.strip()}"')
    for ex in exclude.split():
        ex_c = ex.strip().lstrip("-")
        if ex_c:
            parts.append(f"-{ex_c}")
    if raw.strip():
        parts.append(raw.strip())
    compiled_query = " ".join(parts).strip()
    return {
        "compiled_query": compiled_query,
        "google_url": f"https://www.google.com/search?q={quote(compiled_query)}" if compiled_query else "",
        "duckduckgo_url": f"https://duckduckgo.com/?q={quote(compiled_query)}" if compiled_query else "",
        "bing_url": f"https://www.bing.com/search?q={quote(compiled_query)}" if compiled_query else "",
    }


def run_safe_passive_dork_search(compiled_query: str, limit: int = 12) -> dict[str, Any]:
    """Execute a passive public DuckDuckGo HTML search for a dork without bypassing CAPTCHAs."""
    q = compiled_query.strip()
    if not q:
        return {"query": q, "results": [], "warnings": ["Empty query"]}
    ddg_url = f"https://html.duckduckgo.com/html/?q={quote(q)}"
    results: list[dict[str, str]] = []
    warnings: list[str] = []
    try:
        st, _, body = safe_http_get(
            ddg_url,
            {"User-Agent": "Mozilla/5.0 (compatible; ARGUS-OSINT/2.0)"},
            max_redirects=2,
            max_bytes=1_500_000,
        )
        if st != 200:
            warnings.append(f"Search index returned HTTP {st}; use the compiled Google Search link manually.")
        else:
            text = body.decode("utf-8", errors="replace")
            for raw_href, raw_title in DDG_LINK_RE.findall(text)[:limit]:
                href = html.unescape(raw_href)
                if "uddg=" in href:
                    for part in href.split("?", 1)[-1].split("&"):
                        if part.startswith("uddg="):
                            href = unquote(part[5:])
                            break
                title = re.sub(r"<[^>]+>", "", html.unescape(raw_title)).strip()[:160]
                if href.startswith(("http://", "https://")):
                    host = (urlsplit(href).hostname or "").lower()
                    results.append({"title": title or href, "url": href, "hostname": host})
    except SafeFetchError as exc:
        warnings.append(f"Passive search index unavailable: {exc}")
    return {
        "query": q,
        "search_url": ddg_url,
        "google_url": f"https://www.google.com/search?q={quote(q)}",
        "results": results,
        "warnings": warnings,
    }
