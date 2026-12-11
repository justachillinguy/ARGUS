#!/usr/bin/env python3
"""Stage fresh, versioned ARGUS assets. Never creates or publishes a release."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import tomllib
import zipfile


ROOT = Path(__file__).resolve().parents[1]
ASSETS = {
    "windows": ("ARGUS-Windows-x64-Setup.exe", "windows", "x64", "local"),
    "standalone": ("ARGUS-Android-Standalone-arm64.apk", "android", "arm64-v8a", "local"),
    "connected": ("ARGUS-Android-Connected.apk", "android", "any", "remote"),
}
LOCKS = (
    "backend/requirements.lock",
    "mobile/android/requirements-embedded.txt",
    "mobile/android/gradle/wrapper/gradle-wrapper.properties",
    "frontend/package-lock.json",
    "mobile/package-lock.json",
    "desktop/package-lock.json",
    "desktop/src-tauri/Cargo.lock",
)
SAFE_STATUS = {"not_run", "passed", "failed"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_text(name):
    return (ROOT / name).read_text(encoding="utf-8")


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def release_version():
    version = read_text("VERSION").strip()
    require(bool(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version)), "Invalid VERSION")
    for package in ("desktop", "e2e", "frontend", "mobile"):
        metadata = read_json(ROOT / package / "package.json")
        lock = read_json(ROOT / package / "package-lock.json")
        require(metadata.get("version") == lock.get("version") == lock["packages"][""].get("version") == version,
                f"{package} package/lock version mismatch")
    require(read_json(ROOT / "desktop/src-tauri/tauri.conf.json").get("version") == version, "Tauri version mismatch")
    manifest = tomllib.loads(read_text("desktop/src-tauri/Cargo.toml"))["package"]
    lock = tomllib.loads(read_text("desktop/src-tauri/Cargo.lock"))["package"]
    require(manifest["version"] == version and any(
        p["name"] == manifest["name"] and p["version"] == version for p in lock), "Cargo version mismatch")
    gradle = read_text("mobile/android/app/build.gradle")
    require(re.search(r'^\s*versionName\s+"' + re.escape(version) + r'"\s*$', gradle, re.M), "Gradle versionName mismatch")
    require(re.search(r'^\s*versionCode\s+[1-9][0-9]*\s*$', gradle, re.M), "Missing Android versionCode")
    backend = read_text("backend/app/main.py")
    require(re.search(r'\bversion\s*=\s*"' + re.escape(version) + r'"', backend), "FastAPI version mismatch")
    return version


def apk_details(path, mode, version, aapt, apksigner):
    with zipfile.ZipFile(path) as apk:
        names = set(apk.namelist())
        require(apk.testzip() is None, f"Corrupt APK: {path.name}")
        require("AndroidManifest.xml" in names and "assets/public/index.html" in names, "Missing app manifest/frontend")
        bundled = "lib/arm64-v8a/libpython3.13.so" in names
        arch = set(n.split("/")[1] for n in names if n.startswith("lib/") and n.endswith(".so"))
        if mode == "standalone":
            require(bundled and arch == {"arm64-v8a"}, "Standalone artifact does not contain only ARM64 embedded Python")
            require(any(n.startswith("assets/chaquopy/") for n in names), "No Chaquopy assets")
        else:
            require(not any(n.startswith("assets/chaquopy/") or re.match(r"lib/[^/]+/libpython", n) for n in names),
                    "Connected APK unexpectedly bundles Python")
    badging = subprocess.check_output([aapt, "dump", "badging", str(path)], text=True)
    package_name = "org.argus.osint.standalone" if mode == "standalone" else "org.argus.osint.guided"
    package = re.search(r"^package: name='([^']+)' versionCode='([^']+)' versionName='([^']+)'", badging, re.M)
    gradle = read_text("mobile/android/app/build.gradle")
    version_code = re.search(r"^\s*versionCode\s+([0-9]+)", gradle, re.M)[1]
    require(package and package.groups() == (package_name, version_code, version),
            f"APK identity/version mismatch: expected {package_name} {version} ({version_code})")
    result = subprocess.run([apksigner, "verify", "--print-certs", str(path)], text=True, capture_output=True)
    require(result.returncode == 0, "APK signature invalid or missing; supply a valid debug- or release-signed APK")
    dns = re.findall(r"^Signer #[0-9]+ certificate DN:\s*(.+)$", result.stdout, re.M)
    certs = re.findall(r"^Signer #[0-9]+ certificate SHA-256 digest:\s*([0-9A-Fa-f]{64})$", result.stdout, re.M)
    require(bool(dns) and len(dns) == len(certs), "Cannot identify APK signer")
    status = "debug" if any("CN=Android Debug" in dn for dn in dns) else "signed_unconfirmed"
    return {"signing_status": status, "signer_sha256": [c.lower() for c in certs]}


def windows_details(path):
    with path.open("rb") as stream:
        header = stream.read(64)
        require(len(header) == 64 and header[:2] == b"MZ", "Windows installer is not an executable")
        offset = int.from_bytes(header[60:64], "little")
        stream.seek(offset)
        require(stream.read(4) == b"PE\0\0", "Windows installer is not a PE executable")
    return {"signing_status": "not_verified", "signer_sha256": []}


def stage(args):
    version = release_version()
    require(not git("status", "--porcelain"), "Build and stage from a clean, committed checkout")
    head = git("rev-parse", "HEAD")
    out = args.output.resolve()
    require(not out.exists(), "Use a new staging directory; existing output will not be overwritten")
    provenance = read_json(args.provenance)
    require(isinstance(provenance, dict) and provenance.get("git_commit") == head and
            provenance.get("version") == version, "Build provenance does not match this checkout")
    records = provenance.get("artifacts", {})
    require(isinstance(records, dict) and set(records) <= ASSETS.keys(), "Unexpected provenance artifacts")
    requested = {key: getattr(args, key).resolve() for key in ASSETS if getattr(args, key)}
    require(requested and set(requested) == records.keys(), "Supply exactly the artifacts listed in build provenance")
    require(len(set(requested.values())) == len(requested), "An artifact may not be reused across modes")
    facts = []
    seen = set()
    for key, path in requested.items():
        name, os_name, arch, backend_mode = ASSETS[key]
        require(path.is_file() and path.stat().st_size > 0, f"Missing or empty artifact: {key}")
        actual_hash = sha256(path)
        require(actual_hash not in seen, "Duplicate artifact content")
        seen.add(actual_hash)
        evidence = records[key]
        require(isinstance(evidence, dict) and evidence.get("sha256") == actual_hash, f"Source/build hash mismatch: {key}")
        timestamp = evidence.get("built_at_utc", "")
        date = datetime.strptime(timestamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        now = datetime.now(timezone.utc)
        committed = datetime.fromisoformat(git("show", "-s", "--format=%cI", head))
        require(committed <= date <= now, f"Invalid build timestamp for {key}")
        verification = evidence.get("runtime_verification", "not_run")
        require(verification in SAFE_STATUS, f"Unsupported runtime verification status: {key}")
        require(verification != "passed" or bool(evidence.get("verification_evidence")),
                f"Runtime pass needs a test report: {key}")
        signer = windows_details(path) if key == "windows" else apk_details(
            path, key, version, args.aapt, args.apksigner)
        if signer["signing_status"] == "debug":
            name = name.removesuffix(".apk") + "-debug.apk"
        facts.append({"filename": name, "target_os": os_name, "architecture": arch, "backend_mode": backend_mode,
                      "built_at_utc": timestamp, "artifact_sha256": actual_hash,
                      "verification_status": verification, "verification_evidence": evidence.get("verification_evidence"),
                      **signer})
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".argus-release-", dir=out.parent) as temp:
        temp_dir = Path(temp)
        for key, fact in zip(requested, facts, strict=True):
            target = temp_dir / fact["filename"]
            shutil.copyfile(requested[key], target)
            require(sha256(target) == fact["artifact_sha256"], f"Artifact changed while staging: {key}")
        buildinfo = temp_dir / "BUILDINFO.json"
        buildinfo.write_text(json.dumps({
            "version": version, "git_commit": head, "release_channel": "prerelease",
            "source_lock_sha256": {f: sha256(ROOT / f) for f in LOCKS}, "artifacts": facts,
        }, indent=2) + "\n", encoding="utf-8")
        checksums = [f"{f['artifact_sha256']}  {f['filename']}" for f in facts]
        checksums.append(f"{sha256(buildinfo)}  BUILDINFO.json")
        (temp_dir / "SHA256SUMS.txt").write_text("\n".join(checksums) + "\n", encoding="ascii")
        # No shell expansion or in-place edits; a racing pre-existing output fails closed.
        out.mkdir()
        try:
            for file in temp_dir.iterdir():
                file.replace(out / file.name)
        except OSError:
            shutil.rmtree(out)
            raise
    print(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check-version")
    staging = commands.add_parser("stage")
    staging.add_argument("--output", required=True, type=Path)
    staging.add_argument("--provenance", required=True, type=Path)
    staging.add_argument("--aapt", default="aapt")
    staging.add_argument("--apksigner", default="apksigner")
    for key in ASSETS:
        staging.add_argument(f"--{key}", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "check-version":
            print(release_version())
        else:
            stage(args)
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError, zipfile.BadZipFile) as exc:
        parser.exit(1, f"Release validation failed: {exc}\n")


if __name__ == "__main__":
    main()
