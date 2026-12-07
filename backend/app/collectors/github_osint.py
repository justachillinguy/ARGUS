"""Deep passive GitHub intelligence collector for usernames, emails, and organizations."""
from __future__ import annotations

import json
import re
from urllib.parse import quote, urlsplit

from app.collectors.base import Collector, CollectionResult, entity, evidence
from app.collectors.safe_http import SafeFetchError, safe_http_get

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}")
URL_RE = re.compile(r"https?://[^\s\"'<>()]+", re.I)
GPG_UID_RE = re.compile(r"([A-Za-z0-9 ._-]{2,80})\s*<([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63})>")


class GitHubDeepCollector(Collector):
    module_id = "github.deep"
    name = "GitHub deep OSINT (repos, keys, GPG, social & commits)"
    description = (
        "Collects GitHub profile metadata, linked social accounts, organizations, top repositories, "
        "public gists, SSH/GPG public keys, and commit author names/emails."
    )
    supported_types = ("username", "email", "organization")
    reliability = 0.92
    rate_limit_rpm = 20
    source_url = "https://github.com/"
    data_freshness = "real-time"

    def _gh_json(self, url: str) -> dict | list | None:
        try:
            st, _, body = safe_http_get(
                url,
                {"Accept": "application/vnd.github+json", "User-Agent": "ARGUS-OSINT/2.0"},
                max_redirects=2,
            )
            if st != 200:
                return None
            return json.loads(body.decode("utf-8", errors="replace"))
        except (SafeFetchError, json.JSONDecodeError):
            return None

    def _add_domain(self, result: CollectionResult, source: str, raw_url: str, explanation: str, conf: float = 0.85) -> None:
        url = raw_url.strip()
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        host = (urlsplit(url).hostname or "").lower().rstrip(".")
        if host and "." in host and not host.endswith((".local", ".internal", ".localhost")):
            result.entities.append(entity("domain", host, f"Website ({host})", {"url": url, "source": "github"}, conf))
            result.relationships.append({
                "source": source,
                "target": host,
                "type": "references_domain",
                "explanation": explanation,
                "confidence": conf,
            })

    def _collect_user(self, result: CollectionResult, target: str, login: str, summary: dict) -> None:
        u_q = quote(login, safe="._-")
        profile_url = f"https://github.com/{u_q}"
        user_data = self._gh_json(f"https://api.github.com/users/{u_q}")
        if not isinstance(user_data, dict) or not user_data.get("login"):
            return

        real_login = str(user_data["login"])
        profile_url = str(user_data.get("html_url") or f"https://github.com/{real_login}")
        summary["profile"] = {
            "login": real_login,
            "name": user_data.get("name"),
            "company": user_data.get("company"),
            "location": user_data.get("location"),
            "blog": user_data.get("blog"),
            "twitter_username": user_data.get("twitter_username"),
            "public_repos": user_data.get("public_repos"),
            "public_gists": user_data.get("public_gists"),
            "followers": user_data.get("followers"),
            "created_at": user_data.get("created_at"),
        }

        result.entities.append(entity(
            "social_profile",
            profile_url,
            f"GitHub (@{real_login})",
            {
                "platform": "GitHub",
                "handle": real_login,
                "display_name": user_data.get("name") or real_login,
                "avatar_url": user_data.get("avatar_url") or "",
                "bio": (user_data.get("bio") or "")[:300],
                "public_repos": user_data.get("public_repos"),
                "followers": user_data.get("followers"),
                "matched_by": "email" if "@" in target else "username",
            },
            0.94,
        ))
        result.relationships.append({
            "source": target,
            "target": profile_url,
            "type": "has_account_on",
            "explanation": f"GitHub API confirmed user profile @{real_login}.",
            "confidence": 0.94,
        })

        if user_data.get("avatar_url"):
            av = str(user_data["avatar_url"])
            result.entities.append(entity("image", av, f"GitHub avatar (@{real_login})", {"image_url": av, "platform": "GitHub"}, 0.88))
            result.relationships.append({"source": profile_url, "target": av, "type": "uses_avatar", "explanation": "GitHub profile avatar.", "confidence": 0.88})

        if user_data.get("name"):
            pname = str(user_data["name"]).strip()
            if len(pname) >= 2 and pname.lower() != real_login.lower():
                result.entities.append(entity("person", pname, f"{pname} (GitHub)", {"source": "github"}, 0.86))
                result.relationships.append({"source": profile_url, "target": pname, "type": "possible_name", "explanation": "GitHub profile display name.", "confidence": 0.86})

        if user_data.get("email"):
            em = str(user_data["email"]).strip().lower()
            if EMAIL_RE.fullmatch(em) and "noreply.github.com" not in em:
                result.entities.append(entity("email", em, em, {"source": "github_profile"}, 0.92))
                result.relationships.append({"source": profile_url, "target": em, "type": "exposes_email", "explanation": "GitHub public profile lists this email.", "confidence": 0.92})

        if user_data.get("blog"):
            self._add_domain(result, profile_url, str(user_data["blog"]), "GitHub profile blog/website field.")

        if user_data.get("twitter_username"):
            tw = str(user_data["twitter_username"]).lstrip("@")
            if tw:
                tw_url = f"https://x.com/{tw}"
                result.entities.append(entity("social_profile", tw_url, f"X / Twitter (@{tw})", {"platform": "X", "handle": tw, "url": tw_url}, 0.9))
                result.relationships.append({"source": profile_url, "target": tw_url, "type": "cross_links_to", "explanation": "GitHub profile links X/Twitter handle.", "confidence": 0.9})

        # Linked social_accounts API
        socials = self._gh_json(f"https://api.github.com/users/{u_q}/social_accounts")
        if isinstance(socials, list):
            summary["social_accounts"] = socials[:15]
            for sa in socials[:15]:
                surl = str(sa.get("url") or "").strip()
                prov = str(sa.get("provider") or "social").strip()
                if surl.startswith(("http://", "https://")):
                    result.entities.append(entity("social_profile", surl, f"{prov.title()} (via GitHub)", {"platform": prov, "url": surl, "source": "github_social_accounts"}, 0.92))
                    result.relationships.append({"source": profile_url, "target": surl, "type": "verified_social_link", "explanation": f"GitHub social_accounts API lists {prov} link.", "confidence": 0.92})

        # Organizations
        orgs = self._gh_json(f"https://api.github.com/users/{u_q}/orgs")
        if isinstance(orgs, list):
            summary["orgs"] = [o.get("login") for o in orgs[:15] if o.get("login")]
            for org in orgs[:15]:
                ologin = org.get("login")
                if ologin:
                    result.entities.append(entity("organization", ologin, f"GitHub Org: {ologin}", {"url": f"https://github.com/{ologin}", "source": "github"}, 0.9))
                    result.relationships.append({"source": profile_url, "target": ologin, "type": "member_of", "explanation": "GitHub public organization membership.", "confidence": 0.9})

        # Top public repositories
        repos = self._gh_json(f"https://api.github.com/users/{u_q}/repos?sort=updated&per_page=10")
        if isinstance(repos, list):
            repo_summaries = []
            for r in repos[:10]:
                if not isinstance(r, dict) or not r.get("html_url"):
                    continue
                repo_summaries.append({
                    "name": r.get("full_name"),
                    "url": r.get("html_url"),
                    "language": r.get("language"),
                    "stars": r.get("stargazers_count"),
                    "fork": r.get("fork"),
                    "homepage": r.get("homepage"),
                })
                if r.get("homepage") and str(r["homepage"]).startswith(("http://", "https://")):
                    self._add_domain(result, profile_url, str(r["homepage"]), f"Repository {r.get('full_name')} homepage URL.", 0.8)
            summary["repos"] = repo_summaries

        # Public SSH keys
        try:
            st_k, _, body_k = safe_http_get(f"https://github.com/{u_q}.keys", max_redirects=2)
            if st_k == 200:
                keys = [line.strip() for line in body_k.decode("utf-8", errors="replace").splitlines() if line.strip()]
                if keys:
                    summary["ssh_keys_count"] = len(keys)
                    summary["ssh_key_types"] = sorted({k.split()[0] for k in keys if k.split()})
        except SafeFetchError:
            pass

        # Public GPG keys
        try:
            st_g, _, body_g = safe_http_get(f"https://github.com/{u_q}.gpg", max_redirects=2)
            if st_g == 200 and b"BEGIN PGP PUBLIC KEY BLOCK" in body_g:
                gpg_text = body_g.decode("utf-8", errors="replace")
                summary["has_gpg_keys"] = True
                result.entities.append(entity("pgp_key", f"github:{real_login}:gpg", f"GitHub GPG key (@{real_login})", {"url": f"https://github.com/{u_q}.gpg"}, 0.94))
                result.relationships.append({"source": profile_url, "target": f"github:{real_login}:gpg", "type": "owns_key", "explanation": "GitHub publishes a public GPG key for this user.", "confidence": 0.94})
                for name_m, email_m in GPG_UID_RE.findall(gpg_text):
                    em_l = email_m.lower()
                    if "noreply.github.com" not in em_l:
                        result.entities.append(entity("email", em_l, f"{em_l} (GPG)", {"source": "github_gpg"}, 0.9))
                        result.relationships.append({"source": profile_url, "target": em_l, "type": "exposes_email", "explanation": "Email found in GitHub GPG key UID.", "confidence": 0.9})
        except SafeFetchError:
            pass

        # Public events commit emails
        events = self._gh_json(f"https://api.github.com/users/{u_q}/events/public?per_page=25")
        if isinstance(events, list):
            commit_emails: list[str] = []
            for ev in events[:25]:
                for commit in (ev.get("payload") or {}).get("commits") or []:
                    author = commit.get("author") or {}
                    c_email = str(author.get("email") or "").strip().lower()
                    c_name = str(author.get("name") or "").strip()
                    if c_name and len(c_name) >= 2 and c_name.lower() != real_login.lower() and "noreply" not in c_name.lower():
                        result.entities.append(entity("person", c_name, f"{c_name} (Git commit)", {"source": "github_commit"}, 0.84))
                        result.relationships.append({"source": profile_url, "target": c_name, "type": "possible_name", "explanation": "Git commit author name in public GitHub events.", "confidence": 0.84})
                    if c_email and "noreply.github.com" not in c_email and EMAIL_RE.fullmatch(c_email):
                        commit_emails.append(c_email)
                        result.entities.append(entity("email", c_email, f"{c_email} (Commit)", {"source": "github_commit", "author_name": c_name}, 0.92))
                        result.relationships.append({"source": profile_url, "target": c_email, "type": "exposes_email", "explanation": "GitHub public PushEvent commit metadata exposes author email.", "confidence": 0.92})
            summary["commit_emails"] = sorted(set(commit_emails))

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        summary: dict = {"target": target}

        if "@" in target:
            email_l = target.strip().lower()
            users = self._gh_json(f"https://api.github.com/search/users?q={quote(email_l, safe='')}+in:email&per_page=3")
            matched_logins: list[str] = []
            if isinstance(users, dict):
                for item in (users.get("items") or [])[:2]:
                    if item.get("login"):
                        matched_logins.append(str(item["login"]))
            # Also search public commits by author email
            commits = self._gh_json(f"https://api.github.com/search/commits?q=author-email:{quote(email_l, safe='')}&per_page=8")
            if isinstance(commits, dict):
                commit_repos = []
                for c in (commits.get("items") or [])[:8]:
                    author = c.get("author") or {}
                    if author.get("login") and author["login"] not in matched_logins:
                        matched_logins.append(str(author["login"]))
                    repo = (c.get("repository") or {}).get("full_name")
                    if repo:
                        commit_repos.append(repo)
                if commit_repos:
                    summary["commit_repos"] = sorted(set(commit_repos))
            for login in matched_logins[:2]:
                self._collect_user(result, target, login, summary)
        elif " " not in target and re.fullmatch(r"[A-Za-z0-9._-]+", target.lstrip("@")):
            login = target.lstrip("@")
            self._collect_user(result, target, login, summary)
        else:
            # Organization name search
            slug = re.sub(r"[^a-z0-9-]+", "-", target.lower()).strip("-")
            org_data = self._gh_json(f"https://api.github.com/orgs/{quote(slug)}")
            if isinstance(org_data, dict) and org_data.get("login"):
                org_login = str(org_data["login"])
                org_url = str(org_data.get("html_url") or f"https://github.com/{org_login}")
                summary["org"] = {"login": org_login, "name": org_data.get("name"), "public_repos": org_data.get("public_repos")}
                result.entities.append(entity("social_profile", org_url, f"GitHub Org: {org_login}", {"platform": "GitHub", "handle": org_login, "avatar_url": org_data.get("avatar_url") or ""}, 0.9))
                result.relationships.append({"source": target, "target": org_url, "type": "associated_github_org", "explanation": "GitHub organization match.", "confidence": 0.9})
                if org_data.get("blog"):
                    self._add_domain(result, org_url, str(org_data["blog"]), "GitHub organization website.")

        if summary.get("profile") or summary.get("org") or summary.get("commit_repos"):
            result.evidence.append(evidence(
                self.module_id,
                "GitHub Deep OSINT",
                f"https://github.com/{quote(target.lstrip('@'), safe='._-')}",
                summary,
                0.93,
                "directly_observed",
            ))
        else:
            result.warnings.append(f"No public GitHub profile or commit footprint matched '{target}'.")
        return result
