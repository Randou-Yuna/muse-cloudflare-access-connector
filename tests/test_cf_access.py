#!/usr/bin/env python3
"""Offline tests for data loading, validation, URL guards, and install.

No credentials and no network are needed. Run from the repository root:

    python3 -m unittest discover -s tests -v
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_DIR / "bin"))
from cf_access import CfAccessError, build_url, load_profiles  # noqa: E402
import install as installer  # noqa: E402


def write_profiles(directory: Path, data: object) -> Path:
    path = directory / "profiles.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


VALID = {
    "version": 1,
    "profiles": {
        "example-service": {
            "base_url": "https://service.example.com",
            "allowed_hosts": ["service.example.com"],
            "auth": {
                "client_id": "00000000000000000000000000000000.access",
                "client_secret_credential": "custom.cloudflare-access-example-service-client-secret",
            },
        }
    },
}


class DataLoadingTests(unittest.TestCase):
    def test_valid_data_loads(self):
        with tempfile.TemporaryDirectory() as tmp:
            profiles = load_profiles(write_profiles(Path(tmp), VALID))
        profile = profiles["example-service"]
        self.assertEqual(profile.base_url, "https://service.example.com")
        self.assertEqual(
            build_url(profile, "/health"), "https://service.example.com/health"
        )

    def test_example_data_files_are_valid(self):
        for relative in (
            "profiles.example.json",
            "examples/sd-webui/profiles.example.json",
        ):
            profiles = load_profiles(REPO_DIR / relative)
            self.assertTrue(profiles, relative)

    def test_missing_data_file_is_a_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(CfAccessError):
                load_profiles(Path(tmp) / "profiles.json")

    def test_wrong_version_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_profiles(Path(tmp), {"version": 2, "profiles": {}})
            with self.assertRaises(CfAccessError):
                load_profiles(path)

    def test_http_base_url_rejected(self):
        data = json.loads(json.dumps(VALID))
        data["profiles"]["example-service"]["base_url"] = "http://service.example.com"
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(CfAccessError):
                load_profiles(write_profiles(Path(tmp), data))

    def test_unlisted_base_host_rejected(self):
        data = json.loads(json.dumps(VALID))
        data["profiles"]["example-service"]["allowed_hosts"] = ["other.example.com"]
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(CfAccessError):
                load_profiles(write_profiles(Path(tmp), data))

    def test_secret_value_instead_of_credential_name_rejected(self):
        data = json.loads(json.dumps(VALID))
        auth = data["profiles"]["example-service"]["auth"]
        auth["client_secret_credential"] = "a-real-looking-secret-value"
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(CfAccessError):
                load_profiles(write_profiles(Path(tmp), data))

    def test_credential_name_as_client_id_rejected(self):
        data = json.loads(json.dumps(VALID))
        auth = data["profiles"]["example-service"]["auth"]
        auth["client_id"] = "custom.cloudflare-access-example-service-client-id"
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(CfAccessError):
                load_profiles(write_profiles(Path(tmp), data))


class UrlGuardTests(unittest.TestCase):
    def setUp(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.profile = load_profiles(write_profiles(Path(tmp), VALID))[
                "example-service"
            ]

    def test_absolute_and_protocol_relative_paths_rejected(self):
        with self.assertRaises(CfAccessError):
            build_url(self.profile, "https://evil.example/x")
        with self.assertRaises(CfAccessError):
            build_url(self.profile, "//evil.example/x")


class InstallTests(unittest.TestCase):
    def test_install_preserves_existing_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "custom.cloudflare-access"
            target.mkdir()
            data_file = target / "profiles.json"
            data_file.write_text('{"mine": true}', encoding="utf-8")
            installer.install(target)
            self.assertEqual(data_file.read_text(encoding="utf-8"), '{"mine": true}')
            self.assertTrue((target / "bin" / "cf_access.py").exists())
            self.assertTrue((target / "CONNECTOR.md").exists())

    def test_install_creates_data_from_example_when_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "custom.cloudflare-access"
            installer.install(target)
            profiles = load_profiles(target / "profiles.json")
            self.assertIn("example-service", profiles)


if __name__ == "__main__":
    unittest.main()
