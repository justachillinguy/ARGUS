"""Check relative links in the public ARGUS documentation entry points."""
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
PAGES = (
    "README.md", "CHANGELOG.md", "DEVELOPMENT_STATUS.md", "docs/INSTALLATION.md",
    "docs/ANDROID.md", "docs/WINDOWS.md", "docs/CAPABILITIES.md", "docs/CONFIGURATION.md",
    "docs/TROUBLESHOOTING.md", "docs/ARCHITECTURE.md", "docs/SECURITY.md",
    "docs/NEXT_GENERATION_AUDIT.md", "docs/NEXT_GENERATION_RELEASE_NOTES.md",
)
LINK = re.compile(r"\[[^\]\n]+\]\(([^\s)]+)\)")
failures = []
for name in PAGES:
    page = ROOT / name
    body = re.sub(r"```.*?```", "", page.read_text(encoding="utf-8"), flags=re.DOTALL)
    for url in LINK.findall(body):
        target = urlsplit(url)
        if target.scheme or target.netloc or not target.path:
            continue
        destination = (page.parent / unquote(target.path)).resolve()
        if not destination.is_relative_to(ROOT) or not destination.exists():
            failures.append(f"{name}: {url}")
if failures:
    raise SystemExit("Broken local documentation links:\n" + "\n".join(failures))
print(f"Local links verified across {len(PAGES)} public documentation files.")
