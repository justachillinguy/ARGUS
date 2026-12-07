"""Curated registry of the most important apps, gaming platforms, developer ecosystems, and services."""
from __future__ import annotations

from typing import Any


def _app(
    name: str,
    category: str,
    *,
    play_package: str = "",
    bundle_id: str = "",
    developer: str = "",
    domain: str = "",
    is_game: bool = False,
    supports_email: bool = False,
    supports_username: bool = False,
    aliases: tuple[str, ...] = (),
    osint_notes: str = "",
) -> dict[str, Any]:
    return {
        "name": name,
        "category": category,
        "play_package": play_package,
        "bundle_id": bundle_id,
        "play_url": f"https://play.google.com/store/apps/details?id={play_package}" if play_package else "",
        "developer": developer,
        "domain": domain,
        "is_game": is_game,
        "supports_email_check": supports_email,
        "supports_username_check": supports_username,
        "supports_breach_correlation": bool(domain),
        "aliases": [a.lower() for a in aliases],
        "osint_notes": osint_notes,
    }


IMPORTANT_APPS: list[dict[str, Any]] = [
    # --- Google Ecosystem & Google Play Games ---
    _app(
        "Google Play Games",
        "Gaming / Platform",
        play_package="com.google.android.play.games",
        developer="Google LLC",
        domain="play.google.com",
        is_game=True,
        supports_email=True,
        supports_username=True,
        aliases=("google play games", "play games", "com.google.android.play.games", "google games"),
        osint_notes="Correlates Gmail/Google Workspace signals, public Play Store game/developer matches, gamer handle cross-checks, and optional OAuth/Takeout Gamer ID.",
    ),
    _app("Google", "Ecosystem / Search", play_package="com.google.android.googlequicksearchbox", bundle_id="com.google.GoogleMobile", developer="Google LLC", domain="google.com", supports_email=True, aliases=("google", "gmail", "google workspace")),
    _app("Google Maps", "Navigation / Reviews", play_package="com.google.android.apps.maps", bundle_id="com.google.Maps", developer="Google LLC", domain="maps.google.com", aliases=("google maps", "maps")),
    _app("Google Drive", "Cloud / Storage", play_package="com.google.android.apps.docs", bundle_id="com.google.Drive", developer="Google LLC", domain="drive.google.com", aliases=("google drive", "gdrive")),
    _app("Google Photos", "Media / Cloud", play_package="com.google.android.apps.photos", bundle_id="com.google.photos", developer="Google LLC", domain="photos.google.com", aliases=("google photos",)),
    _app("YouTube", "Video / Social", play_package="com.google.android.youtube", bundle_id="com.google.ios.youtube", developer="Google LLC", domain="youtube.com", supports_username=True, aliases=("youtube", "yt")),
    _app("YouTube Music", "Music / Streaming", play_package="com.google.android.apps.youtube.music", developer="Google LLC", domain="music.youtube.com", aliases=("youtube music",)),

    # --- Developer & Engineering (GitHub first!) ---
    _app(
        "GitHub",
        "Developer / Code",
        play_package="com.github.android",
        bundle_id="com.github.Stormcrow",
        developer="GitHub, Inc.",
        domain="github.com",
        supports_email=True,
        supports_username=True,
        aliases=("github", "github gists", "github pages"),
        osint_notes="Deep profile, organizations, public repos, gists, SSH/GPG keys, social_accounts, and commit author email extraction.",
    ),
    _app("GitLab", "Developer / Code", developer="GitLab Inc.", domain="gitlab.com", supports_email=True, supports_username=True, aliases=("gitlab",)),
    _app("Codeberg", "Developer / Code", developer="Codeberg e.V.", domain="codeberg.org", supports_username=True, aliases=("codeberg",)),
    _app("Bitbucket", "Developer / Code", developer="Atlassian", domain="bitbucket.org", supports_username=True, aliases=("bitbucket",)),
    _app("SourceHut", "Developer / Code", developer="SourceHut", domain="sr.ht", supports_username=True, aliases=("sourcehut", "sr.ht")),
    _app("Stack Overflow", "Developer / Q&A", developer="Stack Exchange", domain="stackoverflow.com", supports_username=True, aliases=("stackoverflow", "stack overflow")),
    _app("Dev.to", "Developer / Community", developer="Forem", domain="dev.to", supports_username=True, aliases=("dev.to", "devto")),
    _app("Hashnode", "Developer / Blogging", developer="Hashnode", domain="hashnode.com", supports_username=True, aliases=("hashnode",)),
    _app("Hacker News", "Developer / Forum", developer="Y Combinator", domain="news.ycombinator.com", supports_username=True, aliases=("hackernews", "hacker news", "yc")),
    _app("NPM", "Developer / Registry", developer="npm, Inc.", domain="npmjs.com", supports_username=True, aliases=("npm",)),
    _app("PyPI", "Developer / Registry", developer="Python Software Foundation", domain="pypi.org", supports_username=True, aliases=("pypi",)),
    _app("Crates.io", "Developer / Registry", developer="Rust Foundation", domain="crates.io", supports_username=True, aliases=("crates.io", "crates")),
    _app("RubyGems", "Developer / Registry", developer="RubyGems", domain="rubygems.org", supports_username=True, aliases=("rubygems",)),
    _app("DockerHub", "Developer / Containers", developer="Docker, Inc.", domain="hub.docker.com", supports_username=True, aliases=("dockerhub", "docker")),
    _app("HuggingFace", "AI / ML Platform", developer="Hugging Face", domain="huggingface.co", supports_username=True, aliases=("huggingface", "hugging face")),
    _app("Kaggle", "AI / Data Science", developer="Google LLC", domain="kaggle.com", supports_username=True, aliases=("kaggle",)),
    _app("Replit", "Developer / IDE", play_package="com.replit.app", developer="Replit", domain="replit.com", supports_username=True, aliases=("replit",)),
    _app("CodePen", "Developer / Frontend", developer="CodePen", domain="codepen.io", supports_username=True, aliases=("codepen",)),
    _app("LeetCode", "Developer / Coding", developer="LeetCode", domain="leetcode.com", supports_username=True, aliases=("leetcode",)),
    _app("Codeforces", "Developer / Competitive", developer="Codeforces", domain="codeforces.com", supports_username=True, aliases=("codeforces",)),
    _app("TryHackMe", "Security / CTF", developer="TryHackMe", domain="tryhackme.com", supports_username=True, aliases=("tryhackme",)),
    _app("HackTheBox", "Security / CTF", developer="Hack The Box", domain="hackthebox.com", supports_username=True, aliases=("hackthebox", "htb")),
    _app("HackerOne", "Security / Bug Bounty", developer="HackerOne", domain="hackerone.com", supports_username=True, aliases=("hackerone",)),
    _app("Bugcrowd", "Security / Bug Bounty", developer="Bugcrowd", domain="bugcrowd.com", supports_username=True, aliases=("bugcrowd",)),
    _app("Keybase", "Identity / Crypto", play_package="io.keybase.ossifrage", developer="Keybase", domain="keybase.io", supports_username=True, aliases=("keybase",)),
    _app("OpenPGP Keyserver", "Identity / PGP", developer="OpenPGP", domain="keys.openpgp.org", supports_email=True, aliases=("openpgp", "pgp")),
    _app("Launchpad", "Developer / Ubuntu", developer="Canonical", domain="launchpad.net", supports_username=True, aliases=("launchpad",)),

    # --- Gaming & Esports ---
    _app("Steam", "Gaming / PC", play_package="com.valvesoftware.android.steam.community", bundle_id="com.valvesoftware.Steam", developer="Valve Corporation", domain="steamcommunity.com", is_game=True, supports_username=True, aliases=("steam",)),
    _app("Discord", "Gaming / Chat", play_package="com.discord", bundle_id="com.hammerandchisel.discord", developer="Discord Inc.", domain="discord.com", is_game=True, supports_username=True, aliases=("discord", "discord vanity")),
    _app("Roblox", "Gaming / Platform", play_package="com.roblox.client", bundle_id="com.roblox.robloxmobile", developer="Roblox Corporation", domain="roblox.com", is_game=True, supports_username=True, aliases=("roblox",)),
    _app("Minecraft (Mojang)", "Gaming / Sandbox", play_package="com.mojang.minecraftpe", bundle_id="com.mojang.minecraftpe", developer="Mojang", domain="minecraft.net", is_game=True, supports_username=True, aliases=("minecraft", "mojang", "namemc")),
    _app("Twitch", "Gaming / Streaming", play_package="tv.twitch.android.app", bundle_id="tv.twitch", developer="Twitch Interactive", domain="twitch.tv", is_game=True, supports_username=True, aliases=("twitch",)),
    _app("Kick", "Gaming / Streaming", play_package="com.kick.mobile", developer="Kick Streaming", domain="kick.com", is_game=True, supports_username=True, aliases=("kick",)),
    _app("Chess.com", "Gaming / Board", play_package="com.chess", bundle_id="com.chess.iphone", developer="Chess.com", domain="chess.com", is_game=True, supports_email=True, supports_username=True, aliases=("chess.com", "chess")),
    _app("Lichess", "Gaming / Board", play_package="org.lichess.mobileapp", bundle_id="org.lichess.mobileapp", developer="Lichess", domain="lichess.org", is_game=True, supports_username=True, aliases=("lichess",)),
    _app("Speedrun.com", "Gaming / Speedruns", developer="Speedrun.com", domain="speedrun.com", is_game=True, supports_username=True, aliases=("speedrun.com", "speedrun")),
    _app("itch.io", "Gaming / Indie", developer="itch.io", domain="itch.io", is_game=True, supports_username=True, aliases=("itch.io", "itch")),
    _app("osu!", "Gaming / Rhythm", developer="ppy Pty Ltd", domain="osu.ppy.sh", is_game=True, supports_username=True, aliases=("osu!", "osu")),
    _app("FACEIT", "Gaming / Esports", play_package="com.faceit.app", developer="FACEIT", domain="faceit.com", is_game=True, supports_username=True, aliases=("faceit",)),
    _app("Trackmania.io", "Gaming / Racing", developer="Trackmania", domain="trackmania.io", is_game=True, supports_username=True, aliases=("trackmania", "trackmania.io")),
    _app("BoardGameGeek", "Gaming / Tabletop", developer="BoardGameGeek", domain="boardgamegeek.com", is_game=True, supports_username=True, aliases=("boardgamegeek", "bgg")),
    _app("Backloggd", "Gaming / Tracker", developer="Backloggd", domain="backloggd.com", is_game=True, supports_username=True, aliases=("backloggd",)),
    _app("Monkeytype", "Gaming / Typing", developer="Monkeytype", domain="monkeytype.com", is_game=True, supports_username=True, aliases=("monkeytype",)),
    _app("Xbox Live", "Gaming / Console", play_package="com.microsoft.xboxone.smartglass", developer="Microsoft Corporation", domain="xbox.com", is_game=True, aliases=("xbox", "xbox live")),
    _app("PlayStation Network", "Gaming / Console", play_package="com.scee.psxandroid", developer="Sony Interactive Entertainment", domain="playstation.com", is_game=True, aliases=("psn", "playstation", "playstation network")),
    _app("Epic Games", "Gaming / PC", developer="Epic Games", domain="epicgames.com", is_game=True, aliases=("epic games", "fortnite")),
    _app("Riot Games", "Gaming / Esports", play_package="com.riotgames.mobile.leagueconnect", developer="Riot Games", domain="riotgames.com", is_game=True, aliases=("riot games", "valorant", "league of legends")),
    _app("Supercell (Clash Royale)", "Gaming / Mobile", play_package="com.supercell.clashroyale", developer="Supercell", domain="supercell.com", is_game=True, aliases=("supercell", "clash royale", "clash of clans", "brawl stars")),
    _app("Brawl Stars", "Gaming / Mobile", play_package="com.supercell.brawlstars", developer="Supercell", domain="supercell.com", is_game=True, aliases=("brawl stars",)),
    _app("PUBG Mobile", "Gaming / Mobile", play_package="com.tencent.ig", developer="Level Infinite", domain="pubgmobile.com", is_game=True, aliases=("pubg", "pubg mobile")),
    _app("Genshin Impact", "Gaming / Mobile", play_package="com.miHoYo.GenshinImpact", developer="COGNOSPHERE PTE. LTD.", domain="hoyoverse.com", is_game=True, aliases=("genshin", "hoyoverse")),
    _app("Among Us", "Gaming / Mobile", play_package="com.innersloth.spacemafia", developer="Innersloth LLC", domain="innersloth.com", is_game=True, aliases=("among us",)),
    _app("Zynga", "Gaming / Mobile", play_package="com.zynga.words3", developer="Zynga", domain="zynga.com", is_game=True, aliases=("zynga",)),

    # --- Social Networks & Creator Platforms ---
    _app("Instagram", "Social Media", play_package="com.instagram.android", bundle_id="com.burbn.instagram", developer="Instagram / Meta", domain="instagram.com", supports_username=True, aliases=("instagram", "ig")),
    _app("TikTok", "Social / Video", play_package="com.zhiliaoapp.musically", bundle_id="com.zhiliaoapp.musically", developer="TikTok Pte. Ltd.", domain="tiktok.com", supports_username=True, aliases=("tiktok",)),
    _app("X", "Social Media", play_package="com.twitter.android", bundle_id="com.atebits.Tweetie2", developer="X Corp.", domain="x.com", supports_username=True, aliases=("x", "twitter", "x / twitter")),
    _app("Facebook", "Social Media", play_package="com.facebook.katana", bundle_id="com.facebook.Facebook", developer="Meta Platforms, Inc.", domain="facebook.com", supports_username=True, aliases=("facebook", "fb")),
    _app("Threads", "Social Media", play_package="com.instagram.barcelona", developer="Meta Platforms, Inc.", domain="threads.net", supports_username=True, aliases=("threads",)),
    _app("Reddit", "Social / Forum", play_package="com.reddit.frontpage", bundle_id="com.reddit.Reddit", developer="reddit Inc.", domain="reddit.com", supports_username=True, aliases=("reddit", "reddit (archive)")),
    _app("LinkedIn", "Social / Professional", play_package="com.linkedin.android", bundle_id="com.linkedin.LinkedIn", developer="LinkedIn", domain="linkedin.com", supports_username=True, aliases=("linkedin",)),
    _app("Snapchat", "Social / Messaging", play_package="com.snapchat.android", bundle_id="com.toyopagroup.picaboo", developer="Snap Inc", domain="snapchat.com", supports_username=True, aliases=("snapchat",)),
    _app("Pinterest", "Social / Visual", play_package="com.pinterest", bundle_id="pinterest", developer="Pinterest", domain="pinterest.com", supports_username=True, aliases=("pinterest",)),
    _app("Bluesky", "Social / Decentralized", play_package="xyz.blueskyweb.app", developer="Bluesky PBLLC", domain="bsky.app", supports_username=True, aliases=("bluesky", "bsky")),
    _app("Mastodon", "Social / Fediverse", play_package="org.joinmastodon.android", developer="Mastodon gGmbH", domain="mastodon.social", supports_username=True, aliases=("mastodon",)),
    _app("Lemmy", "Social / Fediverse", developer="LemmyNet", domain="lemmy.world", supports_username=True, aliases=("lemmy",)),
    _app("Medium", "Publishing", play_package="com.medium.reader", developer="A Medium Corporation", domain="medium.com", supports_username=True, aliases=("medium",)),
    _app("Substack", "Publishing / Newsletters", play_package="com.substack.app", developer="Substack Inc.", domain="substack.com", supports_username=True, aliases=("substack",)),
    _app("WordPress", "Publishing", play_package="org.wordpress.android", developer="Automattic", domain="wordpress.com", supports_username=True, aliases=("wordpress", "wordpress.com")),
    _app("Gravatar", "Identity / Avatars", developer="Automattic", domain="gravatar.com", supports_email=True, supports_username=True, aliases=("gravatar", "gravatar / wordpress")),
    _app("Patreon", "Creator / Funding", play_package="com.patreon.android", developer="Patreon", domain="patreon.com", supports_username=True, aliases=("patreon",)),
    _app("Ko-fi", "Creator / Funding", developer="Ko-fi Labs", domain="ko-fi.com", supports_username=True, aliases=("ko-fi", "kofi")),
    _app("Buy Me a Coffee", "Creator / Funding", developer="Buy Me a Coffee", domain="buymeacoffee.com", supports_username=True, aliases=("buymeacoffee", "buy me a coffee")),
    _app("Gumroad", "Creator / Storefront", developer="Gumroad", domain="gumroad.com", supports_username=True, aliases=("gumroad",)),
    _app("Linktree", "Bio Link Hub", developer="Linktree", domain="linktr.ee", supports_username=True, aliases=("linktree", "linktr.ee")),
    _app("About.me", "Bio Link Hub", developer="About.me", domain="about.me", supports_username=True, aliases=("about.me",)),
    _app("Product Hunt", "Tech / Launches", developer="Product Hunt", domain="producthunt.com", supports_username=True, aliases=("producthunt", "product hunt")),
    _app("Behance", "Design / Portfolio", play_package="com.behance.behance", developer="Adobe", domain="behance.net", supports_username=True, aliases=("behance",)),
    _app("Dribbble", "Design / Portfolio", developer="Dribbble", domain="dribbble.com", supports_username=True, aliases=("dribbble",)),
    _app("DeviantArt", "Art / Community", play_package="com.deviantart.android.damobile", developer="DeviantArt", domain="deviantart.com", supports_username=True, aliases=("deviantart",)),
    _app("Flickr", "Photography", play_package="com.flickr.android", developer="Flickr", domain="flickr.com", supports_username=True, aliases=("flickr",)),
    _app("Vimeo", "Video", play_package="com.vimeo.android.videoapp", developer="Vimeo", domain="vimeo.com", supports_username=True, aliases=("vimeo",)),

    # --- Music, Books, Anime, Media ---
    _app("Spotify", "Music / Streaming", play_package="com.spotify.music", bundle_id="com.spotify.client", developer="Spotify AB", domain="spotify.com", supports_email=True, aliases=("spotify",)),
    _app("SoundCloud", "Music / Streaming", play_package="com.soundcloud.android", developer="SoundCloud", domain="soundcloud.com", supports_username=True, aliases=("soundcloud",)),
    _app("Bandcamp", "Music / Store", play_package="com.bandcamp.android", developer="Bandcamp", domain="bandcamp.com", supports_username=True, aliases=("bandcamp",)),
    _app("Mixcloud", "Music / DJ", play_package="com.mixcloud.player", developer="Mixcloud", domain="mixcloud.com", supports_username=True, aliases=("mixcloud",)),
    _app("Last.fm", "Music / Scrobbler", play_package="fm.last.android", developer="Last.fm", domain="last.fm", supports_username=True, aliases=("last.fm", "lastfm")),
    _app("Genius", "Music / Lyrics", play_package="com.genius.android", developer="Genius", domain="genius.com", supports_username=True, aliases=("genius",)),
    _app("Deezer", "Music / Streaming", play_package="deezer.android.app", developer="Deezer", domain="deezer.com", aliases=("deezer",)),
    _app("Goodreads", "Books / Social", play_package="com.goodreads", developer="Goodreads", domain="goodreads.com", supports_username=True, aliases=("goodreads",)),
    _app("Letterboxd", "Film / Social", play_package="com.letterboxd.letterboxd", developer="Letterboxd", domain="letterboxd.com", supports_username=True, aliases=("letterboxd",)),
    _app("MyAnimeList", "Anime / Tracker", play_package="net.myanimelist.app", developer="MyAnimeList", domain="myanimelist.net", supports_username=True, aliases=("myanimelist", "mal")),
    _app("AniList", "Anime / Tracker", developer="AniList", domain="anilist.co", supports_username=True, aliases=("anilist",)),
    _app("Wattpad", "Reading / Writing", play_package="wp.wattpad", developer="Wattpad", domain="wattpad.com", supports_username=True, aliases=("wattpad",)),
    _app("Netflix", "Video / Streaming", play_package="com.netflix.mediaclient", developer="Netflix, Inc.", domain="netflix.com", aliases=("netflix",)),

    # --- Messaging & Communication ---
    _app("Telegram", "Messaging", play_package="org.telegram.messenger", bundle_id="ph.telegra.Telegraph", developer="Telegram FZ-LLC", domain="t.me", supports_username=True, aliases=("telegram", "t.me")),
    _app("WhatsApp Messenger", "Messaging", play_package="com.whatsapp", bundle_id="net.whatsapp.WhatsApp", developer="WhatsApp LLC", domain="whatsapp.com", aliases=("whatsapp", "whatsapp messenger")),
    _app("Signal", "Messaging / Privacy", play_package="org.thoughtcrime.securesms", developer="Signal Foundation", domain="signal.org", aliases=("signal",)),
    _app("Messenger", "Messaging", play_package="com.facebook.orca", developer="Meta Platforms, Inc.", domain="messenger.com", aliases=("messenger",)),
    _app("Proton Mail", "Email / Privacy", play_package="ch.protonmail.android", developer="Proton AG", domain="proton.me", supports_email=True, aliases=("proton", "proton mail", "protonmail")),

    # --- Productivity, Cloud, Fitness, Finance, Travel ---
    _app("Microsoft / Entra ID", "Identity / Enterprise", play_package="com.microsoft.office.outlook", developer="Microsoft Corporation", domain="microsoft.com", supports_email=True, aliases=("microsoft", "entra", "microsoft / entra id")),
    _app("Slack", "Workspace / Chat", play_package="com.Slack", developer="Slack Technologies", domain="slack.com", aliases=("slack",)),
    _app("Zoom", "Video Conferencing", play_package="us.zoom.videomeetings", developer="Zoom Video Communications", domain="zoom.us", aliases=("zoom",)),
    _app("Notion", "Productivity / Docs", play_package="notion.id", developer="Notion Labs", domain="notion.so", aliases=("notion",)),
    _app("Trello", "Productivity / Boards", play_package="com.trello", developer="Atlassian", domain="trello.com", aliases=("trello",)),
    _app("Figma", "Design / Collaboration", play_package="com.figma.mirror", developer="Figma", domain="figma.com", supports_username=True, aliases=("figma",)),
    _app("Canva", "Design", play_package="com.canva.editor", developer="Canva", domain="canva.com", aliases=("canva",)),
    _app("Adobe", "Design / Creative", play_package="com.adobe.reader", developer="Adobe", domain="adobe.com", aliases=("adobe",)),
    _app("Dropbox", "Cloud / Storage", play_package="com.dropbox.android", developer="Dropbox, Inc.", domain="dropbox.com", aliases=("dropbox",)),
    _app("Duolingo", "Education / Language", play_package="com.duolingo", bundle_id="com.duolingo.DuolingoMobile", developer="Duolingo", domain="duolingo.com", supports_email=True, supports_username=True, aliases=("duolingo",)),
    _app("Strava", "Fitness / GPS", play_package="com.strava", developer="Strava Inc.", domain="strava.com", supports_username=True, aliases=("strava",)),
    _app("MyFitnessPal", "Fitness / Health", play_package="com.myfitnesspal.android", developer="MyFitnessPal", domain="myfitnesspal.com", aliases=("myfitnesspal",)),
    _app("Geocaching", "Outdoor / GPS", play_package="com.groundspeak.geocaching.intro", developer="Groundspeak", domain="geocaching.com", supports_username=True, aliases=("geocaching",)),
    _app("Uber", "Mobility / Travel", play_package="com.ubercab", developer="Uber Technologies", domain="uber.com", aliases=("uber",)),
    _app("Airbnb", "Travel / Lodging", play_package="com.airbnb.android", developer="Airbnb", domain="airbnb.com", aliases=("airbnb",)),
    _app("Amazon Shopping", "E-Commerce", play_package="com.amazon.mShop.android.shopping", developer="Amazon Mobile LLC", domain="amazon.com", aliases=("amazon", "amazon shopping")),
    _app("PayPal", "Finance / Payments", play_package="com.paypal.android.p2pmobile", developer="PayPal", domain="paypal.com", aliases=("paypal",)),
    _app("Coinbase", "Finance / Crypto", play_package="com.coinbase.android", developer="Coinbase", domain="coinbase.com", aliases=("coinbase",)),
    _app("Wikipedia", "Reference / Wiki", play_package="org.wikipedia", developer="Wikimedia Foundation", domain="wikipedia.org", supports_username=True, aliases=("wikipedia",)),
    _app("Archive.org", "Reference / Archive", developer="Internet Archive", domain="archive.org", supports_username=True, aliases=("archive.org",)),
    _app("Pastebin", "Developer / Paste", developer="Pastebin", domain="pastebin.com", supports_username=True, aliases=("pastebin",)),
]


IMPORTANT_BY_KEY: dict[str, dict[str, Any]] = {}
KNOWN_SERVICE_ALIASES_EXPANDED: dict[str, str] = {}
GAME_SERVICE_KEYS_EXPANDED: set[str] = set()

for _entry in IMPORTANT_APPS:
    _key = _entry["name"].lower()
    IMPORTANT_BY_KEY[_key] = _entry
    KNOWN_SERVICE_ALIASES_EXPANDED[_key] = _entry["name"]
    for _al in _entry["aliases"]:
        KNOWN_SERVICE_ALIASES_EXPANDED[_al] = _entry["name"]
    if _entry["play_package"]:
        KNOWN_SERVICE_ALIASES_EXPANDED[_entry["play_package"].lower()] = _entry["name"]
    if _entry["is_game"]:
        GAME_SERVICE_KEYS_EXPANDED.add(_key)


def search_important_apps(
    query: str = "",
    *,
    category: str = "",
    games_only: bool = False,
    limit: int = 150,
) -> list[dict[str, Any]]:
    """Filter curated important apps, Play Games, GitHub, and major platforms."""
    q = query.strip().lower()
    cat = category.strip().lower()
    items: list[dict[str, Any]] = []
    for app in IMPORTANT_APPS:
        if games_only and not app["is_game"]:
            continue
        if cat and cat not in app["category"].lower():
            continue
        if q:
            haystack = " ".join([
                app["name"],
                app["category"],
                app["developer"],
                app["domain"],
                app["play_package"],
                " ".join(app["aliases"]),
            ]).lower()
            if q not in haystack:
                continue
        items.append(app)
        if len(items) >= limit:
            break
    return items


def important_app_categories() -> list[str]:
    return sorted({app["category"] for app in IMPORTANT_APPS})
