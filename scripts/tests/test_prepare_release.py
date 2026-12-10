import argparse
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile


SPEC = importlib.util.spec_from_file_location(
    "prepare_release", Path(__file__).resolve().parents[1] / "prepare_release.py")
release = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(release)


class ReleaseTest(unittest.TestCase):
    @staticmethod
    def android_version_code():
        import re
        return re.search(r"^\s*versionCode\s+(\d+)", release.read_text("mobile/android/app/build.gradle"), re.M)[1]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.head = "b" * 40
        self.win = self.root / "fixture.exe"
        self.apk = self.root / "fixture.apk"
        self.provenance = self.root / "provenance.json"
        self.args = argparse.Namespace(aapt="aapt", apksigner="apksigner", windows=self.win, connected=None,
                                       standalone=None, provenance=self.provenance, output=self.root / "stage")
        mock = patch.object(release, "git", side_effect=lambda *v: {
            "status": "", "rev-parse": self.head, "show": "2000-01-01T00:00:00+00:00"}[v[0]])
        mock.start()
        self.addCleanup(mock.stop)
        stub = bytearray(80)
        stub[:2] = b"MZ"
        stub[60:64] = (64).to_bytes(4, "little")
        stub[64:68] = b"PE\0\0"
        self.win.write_bytes(stub)
        self.write_provenance()

    def write_provenance(self, **overrides):
        record = {"built_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                  "sha256": release.sha256(self.win), **overrides}
        self.provenance.write_text(json.dumps({"version": release.release_version(), "git_commit": self.head,
                                               "artifacts": {"windows": record}}))

    def test_metadata_and_integrity_are_staged(self):
        release.stage(self.args)
        out = self.args.output
        buildinfo = release.read_json(out / "BUILDINFO.json")
        self.assertEqual(buildinfo["release_channel"], "prerelease")
        self.assertEqual(buildinfo["git_commit"], self.head)
        self.assertEqual(buildinfo["artifacts"][0]["signing_status"], "not_verified")
        self.assertEqual(buildinfo["artifacts"][0]["verification_status"], "not_run")
        for line in (out / "SHA256SUMS.txt").read_text().splitlines():
            digest, file = line.split("  ")
            self.assertEqual(digest, release.sha256(out / file))

    def test_cannot_replace_existing_output(self):
        self.args.output.mkdir()
        (self.args.output / "keep").touch()
        with self.assertRaisesRegex(ValueError, "existing output"):
            release.stage(self.args)
        self.assertTrue((self.args.output / "keep").exists())

    def test_rejects_artifact_that_changed_after_build(self):
        self.win.write_bytes(b"other")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            release.stage(self.args)
        self.assertFalse(self.args.output.exists())

    def test_cannot_claim_runtime_pass_without_report(self):
        self.write_provenance(runtime_verification="passed")
        with self.assertRaisesRegex(ValueError, "needs a test report"):
            release.stage(self.args)

    def test_connected_apk_cannot_contain_embedded_python(self):
        with ZipFile(self.apk, "w") as archive:
            for name in ("AndroidManifest.xml", "assets/public/index.html", "lib/arm64-v8a/libpython3.13.so"):
                archive.writestr(name, "fixture")
        with self.assertRaisesRegex(ValueError, "unexpectedly bundles Python"):
            release.apk_details(self.apk, "connected", release.release_version(), "aapt", "apksigner")

    def test_badging_and_debug_signing_verified(self):
        with ZipFile(self.apk, "w") as archive:
            for name in ("AndroidManifest.xml", "assets/public/index.html",
                         "lib/arm64-v8a/libpython3.13.so", "assets/chaquopy/build.json"):
                archive.writestr(name, "fixture")
        version = release.release_version()
        cert = "a" * 64
        with patch.object(release.subprocess, "check_output",
                          return_value=f"package: name='org.argus.osint.standalone' versionCode='{self.android_version_code()}' versionName='{version}'"), patch.object(
            release.subprocess, "run", return_value=argparse.Namespace(returncode=0, stdout=
                f"Signer #1 certificate DN: CN=Android Debug\nSigner #1 certificate SHA-256 digest: {cert}\n")
        ):
            self.assertEqual(release.apk_details(self.apk, "standalone", version, "aapt", "apksigner"),
                             {"signing_status": "debug", "signer_sha256": [cert]})


if __name__ == "__main__":
    unittest.main()
