#!/usr/bin/env python3
"""Offline tests for the transport, the CLI, the examples, and the installer.

No credentials and no network are needed: requests go to a fake service on
the loopback interface, and a stub stands in for Muse's credential helper. Run from the repository root:

    python3 -m unittest discover -s tests -v
"""

import base64
import contextlib
import http.server
import importlib.util
import io
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

REPO_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_DIR / "bin"))
import cf_access  # noqa: E402
from cf_access import CfAccessError, build_url, load_profiles  # noqa: E402
import install as installer  # noqa: E402


def load_cli(name: str, folder: str = "bin"):
    """Import a CLI by path, because its file name may have a hyphen."""
    path = REPO_DIR / folder / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name.replace("-", "_") + "_cli", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cf_access_cli = load_cli("cf-access")
sd_webui_cli = load_cli("sd-webui", "examples/sd-webui")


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

    def assert_rejected(self, *, auth=None, **fields) -> str:
        data = json.loads(json.dumps(VALID))
        entry = data["profiles"]["example-service"]
        entry.update(fields)
        entry["auth"].update(auth or {})
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(CfAccessError) as caught:
                load_profiles(write_profiles(Path(tmp), data))
        return str(caught.exception)

    def test_secret_in_the_wrong_field_is_rejected_and_never_echoed(self):
        secret = "0123456789abcdef" * 4
        for field in ("client_id", "client_secret_credential"):
            for value in (secret, f"!{secret}"):
                with self.subTest(field=field, value=value):
                    message = self.assert_rejected(auth={field: value})
                    self.assertNotIn(secret, message)

    def test_trailing_newline_rejected(self):
        self.assert_rejected(auth={"client_id": "0.access\n"})
        self.assert_rejected(auth={"client_secret_credential": "custom.x\n"})
        self.assert_rejected(allowed_hosts=["service.example.com", "a.example.com\n"])

    def test_base_url_that_would_swallow_paths_rejected(self):
        for suffix in ("?a=1", "/#", "#top", ":99999"):
            with self.subTest(suffix=suffix):
                self.assert_rejected(base_url="https://service.example.com" + suffix)

    def test_non_utf8_data_file_is_a_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "profiles.json"
            path.write_bytes(b'{"\xff": 1}')
            with self.assertRaises(CfAccessError):
                load_profiles(path)

    def test_broken_profile_does_not_block_the_others(self):
        data = json.loads(json.dumps(VALID))
        data["profiles"]["broken"] = {"base_url": "http://x"}
        with tempfile.TemporaryDirectory() as tmp:
            path = write_profiles(Path(tmp), data)
            self.assertEqual(
                cf_access.get_profile("example-service", path).name, "example-service"
            )
            with self.assertRaises(CfAccessError):
                cf_access.get_profile("broken", path)
            valid, errors = cf_access.check_profiles(path)
        self.assertEqual((list(valid), list(errors)), (["example-service"], ["broken"]))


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

    def test_unencoded_paths_rejected(self):
        for path in ("/a b", "/a#b", "/a\r\nX: y", "/中文"):
            with self.subTest(path=path):
                with self.assertRaises(CfAccessError):
                    build_url(self.profile, path)

    def test_encoded_path_and_query_pass_unchanged(self):
        path = "/a%20b/%E4%B8%AD?q=[1]&r={x}|'~"
        self.assertEqual(
            build_url(self.profile, path), "https://service.example.com" + path
        )


class FakeService(http.server.BaseHTTPRequestHandler):
    """Answers from server.replies, {(method, path): (status, headers, body)}."""

    def log_message(self, *args):
        pass

    def _reply(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.server.seen.append((self.command, self.path, self.headers, body))
        status, headers, reply = self.server.replies.get(
            (self.command, self.path), (404, {}, b"")
        )
        if callable(reply):
            status, reply = reply(body)
        self.send_response(status)
        for name, value in {"Content-Length": str(len(reply)), **headers}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(reply)

    do_GET = do_POST = do_DELETE = _reply


JSON = {"Content-Type": "application/json"}


class ServiceTestCase(unittest.TestCase):
    def setUp(self):
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeService)
        self.server.replies, self.server.seen = {}, []
        # A short poll keeps shutdown(), and so the whole suite, fast.
        threading.Thread(
            target=self.server.serve_forever, args=(0.01,), daemon=True
        ).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        # Built directly, because load_profiles rightly refuses http and IPs.
        self.profile = cf_access.Profile(
            name="fake",
            base_url=f"http://127.0.0.1:{self.server.server_port}",
            allowed_hosts=("127.0.0.1",),
            client_id="0.access",
            client_secret_credential="custom.fake-client-secret",
        )
        self.attach = self.patch(
            cf_access,
            "add_surrogate_to_request",
            side_effect=lambda req, credential, allowed_hosts=None: req.add_header(
                "CF-Access-Client-Secret", "hsurr:fake"
            ),
        )
        for cli in (cf_access_cli, sd_webui_cli):
            self.patch(cli, "get_profile", return_value=self.profile)

    def patch(self, target, name, **kwargs):
        patcher = mock.patch.object(target, name, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def run_cli(self, cli, *argv):
        """Run a CLI. Its stdout must be exactly one line of JSON."""
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["cli", *argv]):
            with contextlib.redirect_stdout(out):
                code = cli.main()
        self.assertEqual(out.getvalue().count("\n"), 1)
        return code, json.loads(out.getvalue())


class TransportTests(ServiceTestCase):
    def test_muse_credential_contract(self):
        """Muse's helper gets one call per request, and its surrogate is sent."""
        self.server.replies["GET", "/x"] = (200, JSON, b"{}")
        cf_access.request(self.profile, "GET", "/x")
        self.attach.assert_called_once_with(
            mock.ANY, "custom.fake-client-secret", allowed_hosts=("127.0.0.1",)
        )
        self.assertIsInstance(
            self.attach.call_args.args[0], cf_access.urllib.request.Request
        )
        headers = self.server.seen[0][2]
        self.assertEqual(headers["CF-Access-Client-Id"], "0.access")
        self.assertEqual(headers["CF-Access-Client-Secret"], "hsurr:fake")
        self.assertEqual(headers["User-Agent"], "muse-cloudflare-access-connector/1.0")

    def test_environment_proxy_still_applies(self):
        self.server.replies["GET", "http://service.invalid/x"] = (200, JSON, b"{}")
        proxied = cf_access.Profile(
            "p", "http://service.invalid", ("service.invalid",), "0.access", "custom.x"
        )
        env = {"http_proxy": self.profile.base_url, "no_proxy": "", "NO_PROXY": ""}
        with mock.patch.dict("os.environ", env):
            status, _headers, _body = cf_access.request(proxied, "GET", "/x")
        self.assertEqual(status, 200)

    def test_redirect_refused_and_only_host_reported(self):
        location = "https://team.cloudflareaccess.com/login?meta=token"
        self.server.replies["GET", "/x"] = (302, {"Location": location}, b"")
        with self.assertRaises(CfAccessError) as caught:
            cf_access.request(self.profile, "GET", "/x")
        self.assertIn("team.cloudflareaccess.com", str(caught.exception))
        self.assertNotIn("token=", str(caught.exception))
        self.assertNotIn("meta", str(caught.exception))
        self.assertEqual(len(self.server.seen), 1)

    def test_http_error_status_is_returned(self):
        self.server.replies["GET", "/x"] = (403, {}, b"denied")
        status, _headers, body = cf_access.request(self.profile, "GET", "/x")
        self.assertEqual((status, body), (403, b"denied"))

    def test_truncated_responses_and_helper_failures_are_cf_access_errors(self):
        for status in (200, 500):
            self.server.replies["GET", "/x"] = (status, {"Content-Length": "9"}, b"{}")
            with self.subTest(status=status), self.assertRaises(CfAccessError):
                cf_access.request(self.profile, "GET", "/x")
        self.attach.side_effect = KeyError("unregistered")
        with self.assertRaises(CfAccessError):
            cf_access.request(self.profile, "GET", "/x")

    def test_raw_body_and_headers_are_sent(self):
        self.server.replies["POST", "/x"] = (200, JSON, b"{}")
        cf_access.request(self.profile, "POST", "/x", body=b"\x00\xff")
        cf_access.request(
            self.profile, "POST", "/x", body=b"a=1",
            headers={"content-type": "application/x-www-form-urlencoded", "X-A": "1"},
        )
        (_, _, default, raw), (_, _, custom, _) = self.server.seen
        self.assertEqual(raw, b"\x00\xff")
        self.assertEqual(default["Content-Type"], "application/octet-stream")
        self.assertEqual(
            custom.get_all("Content-Type"), ["application/x-www-form-urlencoded"]
        )
        self.assertEqual(custom["X-A"], "1")

    def test_reserved_and_malformed_headers_rejected(self):
        for name, value in (
            ("CF-Access-Client-Id", "x"),
            ("cf-access-client-secret", "x"),
            ("Authorization", "x"),
            ("Cookie", "x"),
            ("Host", "evil.example"),
            ("Transfer-Encoding", "chunked"),
            ("X-A ", "x"),
            ("X-A", "private\r\nHost: evil.example"),
        ):
            with self.subTest(name=name), self.assertRaises(CfAccessError) as caught:
                cf_access.request(self.profile, "GET", "/x", headers={name: value})
            self.assertNotIn("private", str(caught.exception))
        self.assertEqual(self.server.seen, [])
        self.attach.assert_not_called()

    def test_empty_json_response_is_none(self):
        self.server.replies["DELETE", "/x"] = (204, {}, b"")
        self.assertIsNone(cf_access.request_json(self.profile, "DELETE", "/x"))


class GenericCliTests(ServiceTestCase):
    BASE = ("request", "--profile", "f", "--path", "/x")

    def test_output_file_keeps_binary_unchanged(self):
        pdf = b"%PDF\x00\xff\xfe"
        self.server.replies["GET", "/x"] = (200, {"Content-Type": "application/pdf"}, pdf)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp).resolve() / "new" / "a.pdf"
            args = (*self.BASE, "--output-file", str(target))
            self.assertEqual(
                self.run_cli(cf_access_cli, *args),
                (0, {
                    "status": 200,
                    "output_file": str(target),
                    "bytes": len(pdf),
                    "content_type": "application/pdf",
                }),
            )
            self.assertEqual(target.read_bytes(), pdf)
            self.assertEqual(self.server.seen[0][2]["Accept"], "*/*")
            # An existing file is refused before anything is sent.
            self.assertEqual(self.run_cli(cf_access_cli, *args)[0], 1)
            self.assertEqual(len(self.server.seen), 1)

    def test_error_response_is_printed_instead_of_saved(self):
        self.server.replies["GET", "/x"] = (404, JSON, b'{"detail":"none"}')
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "a"
            result = self.run_cli(cf_access_cli, *self.BASE, "--output-file", str(target))
            self.assertFalse(target.exists())
        self.assertEqual(result, (0, {"status": 404, "body": {"detail": "none"}}))

    def test_large_json_is_previewed(self):
        limit = cf_access_cli.MAX_JSON_BODY
        for size, whole in ((limit, True), (limit + 1, False)):
            reply = b'"' + b"a" * (size - 2) + b'"'
            self.server.replies["GET", "/x"] = (200, JSON, reply)
            with self.subTest(size=size):
                _code, result = self.run_cli(cf_access_cli, *self.BASE)
                self.assertEqual("body" in result, whole)
                self.assertEqual(result.get("body_truncated", False), not whole)
                self.assertEqual("hint" in result, not whole)

    def test_response_headers_without_cookies(self):
        self.server.replies["GET", "/x"] = (
            200, {**JSON, "Link": "next", "Set-Cookie": "CF_Authorization=jwt"}, b"{}"
        )
        _code, plain = self.run_cli(cf_access_cli, *self.BASE)
        self.assertNotIn("headers", plain)
        _code, result = self.run_cli(cf_access_cli, *self.BASE, "--include-headers")
        self.assertEqual(result["headers"]["Link"], "next")
        self.assertNotIn("jwt", json.dumps(result))

    def test_body_file_and_header_options(self):
        self.server.replies["POST", "/x"] = (200, JSON, b"{}")
        with tempfile.NamedTemporaryFile() as body:
            body.write(b"a,b\xff")
            body.flush()
            code, _result = self.run_cli(
                cf_access_cli, *self.BASE, "--method", "POST",
                "--body-file", body.name, "--header", "Content-Type: text/csv",
            )
        self.assertEqual(code, 0)
        self.assertEqual(self.server.seen[0][2]["Content-Type"], "text/csv")
        self.assertEqual(self.server.seen[0][3], b"a,b\xff")

    def test_profiles_lists_valid_and_invalid_entries(self):
        data = json.loads(json.dumps(VALID))
        with tempfile.TemporaryDirectory() as tmp:
            env = {"CF_ACCESS_PROFILES": str(write_profiles(Path(tmp), data))}
            with mock.patch.dict("os.environ", env):
                code, result = self.run_cli(cf_access_cli, "profiles")
                self.assertEqual((code, set(result)), (0, {"profiles"}))
                data["profiles"]["broken"] = {}
                write_profiles(Path(tmp), data)
                code, result = self.run_cli(cf_access_cli, "profiles")
                self.assertEqual(code, 0)
                self.assertEqual(len(result["profiles"]), 1)
                self.assertEqual(list(result["invalid_profiles"]), ["broken"])
                del data["profiles"]["example-service"]
                write_profiles(Path(tmp), data)
                self.assertEqual(self.run_cli(cf_access_cli, "profiles")[0], 1)

    def test_json_body_parsed_whatever_the_header_case(self):
        for name in ("Content-Type", "content-type"):
            self.server.replies["GET", "/x"] = (200, {name: "application/json"}, b'{"a":1}')
            with self.subTest(name=name):
                self.assertEqual(
                    self.run_cli(cf_access_cli, "request", "--profile", "f", "--path", "/x"),
                    (0, {"status": 200, "body": {"a": 1}}),
                )

    def test_bad_input_is_a_json_error(self):
        base = ("request", "--profile", "f", "--path", "/x")
        with tempfile.NamedTemporaryFile() as body:
            body.write(b'"\xff"')
            body.flush()
            for extra in (("--json-file", body.name), ("--timeout", "-1")):
                with self.subTest(extra=extra):
                    code, result = self.run_cli(cf_access_cli, *base, *extra)
                    self.assertEqual((code, result["ok"]), (1, False))


class Txt2imgTests(ServiceTestCase):
    PNG = b"\x89PNG\r\n\x1a\n" + b"data"

    def setUp(self):
        super().setUp()
        self.options = {"samples_format": "avif"}
        self.failing_formats = set()
        self.format_during_generation = None
        self.generation_status = 200

        def set_options(body):
            value = json.loads(body)
            if value["samples_format"] in self.failing_formats:
                return 500, b"no"
            self.options.update(value)
            return 200, b"null"

        def generate(_body):
            self.format_during_generation = self.options["samples_format"]
            image = base64.b64encode(self.PNG).decode()
            return self.generation_status, json.dumps({"images": [image]}).encode()

        self.server.replies.update(
            {
                ("GET", "/sdapi/v1/options"): (
                    200, JSON, lambda _b: (200, json.dumps(self.options).encode())
                ),
                ("POST", "/sdapi/v1/options"): (200, JSON, set_options),
                ("POST", "/sdapi/v1/txt2img"): (200, JSON, generate),
            }
        )
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def generate(self, output_dir="out", **payload):
        request_file = self.tmp / "request.json"
        request_file.write_text(json.dumps({"prompt": "p", **payload}), encoding="utf-8")
        return self.run_cli(
            sd_webui_cli, "txt2img", "--request-file", str(request_file),
            "--output-dir", str(self.tmp / output_dir),
        )

    def test_pins_png_saves_images_and_restores(self):
        code, result = self.generate(override_settings={"other": 1})
        self.assertEqual(code, 0)
        self.assertEqual(set(result), {"image_paths", "metadata_path"})
        self.assertEqual(Path(result["image_paths"][0]).read_bytes(), self.PNG)
        self.assertEqual(self.format_during_generation, "png")
        self.assertEqual(self.options["samples_format"], "avif")
        sent = json.loads(self.server.seen[2][3])
        self.assertEqual(
            sent["override_settings"], {"other": 1, "samples_format": "png"}
        )
        self.assertIs(sent["do_not_save_samples"], False)
        self.assertIs(sent["do_not_save_grid"], False)

    def test_request_can_opt_out_of_saving_on_the_server(self):
        self.assertEqual(self.generate(do_not_save_samples=True)[0], 0)
        self.assertIs(json.loads(self.server.seen[2][3])["do_not_save_samples"], True)

    def test_png_server_options_are_not_touched(self):
        self.options["samples_format"] = "png"
        self.assertEqual(self.generate()[0], 0)
        self.assertEqual(
            [(method, path) for method, path, *_ in self.server.seen],
            [("GET", "/sdapi/v1/options"), ("POST", "/sdapi/v1/txt2img")],
        )

    def test_restores_after_failed_generation(self):
        self.generation_status = 500
        self.assertEqual(self.generate()[0], 1)
        self.assertEqual(self.options["samples_format"], "avif")

    def test_failed_restore_is_reported_with_the_images(self):
        self.failing_formats.add("avif")
        code, result = self.generate()
        self.assertEqual(code, 0)
        self.assertTrue(result["image_paths"])
        self.assertIn("samples_format", result["warning"])

    def test_bad_arguments_fail_before_any_request(self):
        (self.tmp / "file").write_text("x")
        for kwargs in ({"output_dir": "file"}, {"override_settings": [1]}):
            with self.subTest(kwargs=kwargs):
                code, result = self.generate(**kwargs)
                self.assertEqual((code, result["ok"]), (1, False))
        self.assertEqual(self.server.seen, [])


class InstallTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.target = Path(tmp.name) / "custom.cloudflare-access"

    def add_example(self, name: str):
        """Offer one more example, so the tests do not depend on a real one."""
        examples = Path(self.target.parent) / "repo-examples"
        (examples / name).mkdir(parents=True)
        for file in (f"{name}.py", "README.md", "profiles.example.json"):
            (examples / name / file).write_text("new", encoding="utf-8")
        patcher = mock.patch.object(installer, "EXAMPLES_DIR", examples)
        self.addCleanup(patcher.stop)
        patcher.start()

    def helpers(self) -> set[str]:
        return {path.name for path in (self.target / "bin").iterdir()}

    def test_sd_webui_example_installs_completely(self):
        installer.install(self.target, ["sd-webui"])
        self.assertIn("sd-webui.py", self.helpers())
        for doc in ("README.md", "profiles.example.json"):
            self.assertTrue((self.target / "examples/sd-webui" / doc).exists())

    def test_core_only_by_default(self):
        installer.install(self.target)
        self.assertEqual(self.helpers(), {"cf_access.py", "cf-access.py", "install.py"})
        self.assertFalse((self.target / "examples").exists())

    def test_installed_example_is_refreshed_by_a_plain_update(self):
        self.add_example("demo")
        installer.install(self.target, ["demo"])
        helper = self.target / "bin" / "demo.py"
        helper.write_text("old", encoding="utf-8")
        installer.install(self.target)
        self.assertEqual(helper.read_text(encoding="utf-8"), "new")
        self.assertTrue((self.target / "examples/demo/README.md").exists())

    def test_update_refreshes_sd_webui_from_early_versions(self):
        (self.target / "bin").mkdir(parents=True)
        helper = self.target / "bin" / "sd-webui.py"
        helper.write_text("old", encoding="utf-8")
        installer.install(self.target)
        self.assertNotEqual(helper.read_text(encoding="utf-8"), "old")

    def test_own_helpers_are_never_overwritten(self):
        self.add_example("demo")
        (self.target / "bin").mkdir(parents=True)
        for name in ("wiki.py", "demo.py"):
            (self.target / "bin" / name).write_text("mine", encoding="utf-8")
        installer.install(self.target)
        with self.assertRaises(ValueError):
            installer.install(self.target, ["demo"])
        for name in ("wiki.py", "demo.py"):
            text = (self.target / "bin" / name).read_text(encoding="utf-8")
            self.assertEqual(text, "mine")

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

    def test_install_onto_itself_is_refused(self):
        with self.assertRaises(ValueError):
            installer.install(REPO_DIR)


if __name__ == "__main__":
    unittest.main()
