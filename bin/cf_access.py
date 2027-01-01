#!/usr/bin/env python3
"""Generic Cloudflare Access service-token transport for Muse.

Code and data are separate in this connector:

- Code (this file and the other helpers) contains no hostnames, no
  credential names, and no service-specific logic. It is safe to publish.
- Data (profiles.json, created by the user at install time) names each
  service behind Cloudflare Access: its base URL, the hosts it may call,
  and the two registered Muse credentials that carry its service token.
  The data file holds credential names only, never credential values.
- Secrets live only in Muse's secure credential store. Helpers handle
  hsurr: surrogates from dynamic_credentials.py, and Muse swaps in the
  real values on approved HTTPS requests to registered hosts.

There is no database. The data file is plain JSON, read at process start,
and helpers are stateless one-shot processes.
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import add_surrogate_to_request  # noqa: E402

CONNECTOR_DIR = Path(__file__).resolve().parent.parent
DEFAULT_PROFILES_PATH = CONNECTOR_DIR / "profiles.json"
PROFILES_ENV_VAR = "CF_ACCESS_PROFILES"
SCHEMA_VERSION = 1
_CREDENTIAL_NAME_RE = re.compile(r"^custom\.[a-z0-9][a-z0-9-]*$")
_HOST_RE = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$")


class CfAccessError(RuntimeError):
    """Raised when profile data or a request is not allowed."""


@dataclass(frozen=True)
class Profile:
    name: str
    base_url: str
    allowed_hosts: tuple[str, ...]
    client_id_credential: str
    client_secret_credential: str


def profiles_path() -> Path:
    override = os.environ.get(PROFILES_ENV_VAR)
    return Path(override) if override else DEFAULT_PROFILES_PATH


def load_profiles(path: Path | None = None) -> dict[str, Profile]:
    """Load and validate the data file. Raises CfAccessError on bad data."""
    data_path = path or profiles_path()
    try:
        raw = json.loads(data_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise CfAccessError(
            f"profiles data file not found: {data_path}. "
            "Copy profiles.example.json to profiles.json and edit it."
        ) from exc
    except json.JSONDecodeError as exc:
        raise CfAccessError(f"profiles data file is not valid JSON: {exc}") from exc
    if not isinstance(raw, dict) or raw.get("version") != SCHEMA_VERSION:
        raise CfAccessError(
            f"profiles data must be an object with \"version\": {SCHEMA_VERSION}"
        )
    entries = raw.get("profiles")
    if not isinstance(entries, dict) or not entries:
        raise CfAccessError("profiles data must contain a non-empty \"profiles\" object")
    profiles: dict[str, Profile] = {}
    for name, entry in entries.items():
        profiles[name] = _parse_profile(name, entry)
    return profiles


def _parse_profile(name: str, entry: object) -> Profile:
    if not isinstance(entry, dict):
        raise CfAccessError(f"profile {name}: entry must be an object")
    credentials = entry.get("credentials")
    if not isinstance(credentials, dict):
        raise CfAccessError(f"profile {name}: \"credentials\" must be an object")
    allowed_hosts = entry.get("allowed_hosts")
    if not isinstance(allowed_hosts, list) or not allowed_hosts:
        raise CfAccessError(f"profile {name}: \"allowed_hosts\" must be a non-empty list")
    profile = Profile(
        name=name,
        base_url=str(entry.get("base_url", "")).rstrip("/"),
        allowed_hosts=tuple(str(h).lower() for h in allowed_hosts),
        client_id_credential=str(credentials.get("client_id", "")),
        client_secret_credential=str(credentials.get("client_secret", "")),
    )
    _validate_profile(profile)
    return profile


def _validate_profile(profile: Profile) -> None:
    parsed = urllib.parse.urlparse(profile.base_url)
    if parsed.scheme != "https":
        raise CfAccessError(
            f"profile {profile.name}: base_url must use https, got {parsed.scheme!r}"
        )
    if parsed.username or parsed.password:
        raise CfAccessError(
            f"profile {profile.name}: base_url must not embed credentials"
        )
    host = (parsed.hostname or "").lower()
    if host not in profile.allowed_hosts:
        raise CfAccessError(
            f"profile {profile.name}: base_url host {host!r} is not in allowed_hosts"
        )
    for allowed in profile.allowed_hosts:
        if not _HOST_RE.match(allowed):
            raise CfAccessError(
                f"profile {profile.name}: allowed host {allowed!r} is not a DNS name"
            )
    if len(set(profile.allowed_hosts)) != len(profile.allowed_hosts):
        raise CfAccessError(f"profile {profile.name}: allowed_hosts has duplicates")
    for label, credential in (
        ("client_id", profile.client_id_credential),
        ("client_secret", profile.client_secret_credential),
    ):
        if not _CREDENTIAL_NAME_RE.match(credential):
            raise CfAccessError(
                f"profile {profile.name}: credentials.{label} must be a registered "
                f"credential name like custom.<provider>, got {credential!r}"
            )
    if profile.client_id_credential == profile.client_secret_credential:
        raise CfAccessError(
            f"profile {profile.name}: client_id and client_secret credentials "
            "must be two different registered credentials"
        )


def get_profile(name: str, path: Path | None = None) -> Profile:
    profiles = load_profiles(path)
    if name not in profiles:
        known = ", ".join(sorted(profiles))
        raise CfAccessError(f"unknown profile {name!r}; known profiles: {known}")
    return profiles[name]


def build_url(profile: Profile, path: str) -> str:
    if not path.startswith("/") or path.startswith("//"):
        raise CfAccessError(f"path must start with a single '/': {path!r}")
    url = profile.base_url + path
    parsed = urllib.parse.urlparse(url)
    if (parsed.hostname or "").lower() not in profile.allowed_hosts:
        raise CfAccessError(f"refusing request to unlisted host in {url!r}")
    return url


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise CfAccessError(
            "redirect refused on an authenticated Cloudflare Access request; "
            "a redirect usually means the Service Auth policy did not accept "
            "the service token"
        )


def request(
    profile: Profile,
    method: str,
    path: str,
    *,
    json_body: object | None = None,
    timeout: float = 60.0,
) -> tuple[int, dict[str, str], bytes]:
    """Send one authenticated request and return (status, headers, body).

    HTTP error statuses are returned, not raised, so callers can report the
    service's own error body. Transport errors raise CfAccessError.
    """
    url = build_url(profile, path)
    data = None
    headers = {"Accept": "application/json"}
    if json_body is not None:
        data = json.dumps(json_body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    add_surrogate_to_request(
        req, profile.client_id_credential, allowed_hosts=profile.allowed_hosts
    )
    add_surrogate_to_request(
        req, profile.client_secret_credential, allowed_hosts=profile.allowed_hosts
    )
    opener = urllib.request.build_opener(_NoRedirect())
    try:
        with opener.open(req, timeout=timeout) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers or {}), exc.read()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise CfAccessError(f"request to {url} failed: {exc}") from exc


def request_json(
    profile: Profile,
    method: str,
    path: str,
    *,
    json_body: object | None = None,
    timeout: float = 60.0,
) -> object:
    status, _headers, body = request(
        profile, method, path, json_body=json_body, timeout=timeout
    )
    if not 200 <= status < 300:
        preview = body[:500].decode("utf-8", errors="replace")
        raise CfAccessError(f"HTTP {status} from {path}: {preview}")
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CfAccessError(f"response from {path} was not JSON: {exc}") from exc
