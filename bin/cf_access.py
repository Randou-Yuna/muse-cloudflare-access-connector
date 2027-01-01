#!/usr/bin/env python3
"""Generic Cloudflare Access service-token transport for Muse.

Code and data are separate in this connector:

- Code (this file and the other helpers) contains no hostnames, no
  credential names, and no service-specific logic. It is safe to publish.
- Data (profiles.json, created by the user at install time) names each
  service behind Cloudflare Access: its base URL, the hosts it may call,
  its service-token client ID, and the registered Muse credential that
  carries its client secret. The client ID is an identifier, not a
  secret; it cannot authenticate on its own.
- The client secret lives only in Muse's secure credential store.
  Helpers handle its hsurr: surrogate from dynamic_credentials.py, and
  Muse swaps in the real value on approved HTTPS requests to registered
  hosts. A request carries exactly one surrogate, because Muse's egress
  refuses requests that match multiple credential surrogates.

There is no database. The data file is plain JSON, read at process start,
and helpers are stateless one-shot processes.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
try:
    from dynamic_credentials import add_surrogate_to_request  # noqa: E402
except ImportError as _exc:  # Outside Muse (for example CI): data loading
    # and validation still work; only authenticated requests need the store.
    _IMPORT_ERROR = str(_exc)

    def add_surrogate_to_request(req, credential, allowed_hosts=None):  # noqa: ANN001
        raise RuntimeError(
            "dynamic_credentials is unavailable outside Muse; "
            f"authenticated requests need the Muse credential store ({_IMPORT_ERROR})"
        )

CONNECTOR_DIR = Path(__file__).resolve().parent.parent
DEFAULT_PROFILES_PATH = CONNECTOR_DIR / "profiles.json"
PROFILES_ENV_VAR = "CF_ACCESS_PROFILES"
SCHEMA_VERSION = 1
# Use these with fullmatch: "$" would also accept a trailing newline.
_CREDENTIAL_NAME_RE = re.compile(r"custom\.[a-z0-9][a-z0-9-]*")
_CLIENT_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
# Cloudflare issues client secrets as 64 hex digits; client IDs never are.
_CLIENT_SECRET_RE = re.compile(r"[0-9A-Fa-f]{64}")
_HOST_RE = re.compile(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+")
# Printable ASCII without space or "#". http.client refuses the rest, except
# "#", where urllib silently drops everything after it from the request.
_PATH_RE = re.compile(r"/[!\"$-~]*")
_HEADER_NAME_RE = re.compile(r"[A-Za-z0-9!#$%&'*+.^_`|~-]+")
_HEADER_VALUE_RE = re.compile(r"[\t -~]*")
# Callers may not set these. They carry credentials, which belong in Muse's
# store, or they decide where the request goes and how it is framed.
_RESERVED_HEADERS = frozenset(
    {
        "authorization",
        "connection",
        "content-length",
        "cookie",
        "host",
        "proxy-authorization",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
    }
)
_RESERVED_HEADER_PREFIX = "cf-access-"


class CfAccessError(RuntimeError):
    """Raised when profile data or a request is not allowed."""


@dataclass(frozen=True)
class Profile:
    name: str
    base_url: str
    allowed_hosts: tuple[str, ...]
    client_id: str
    client_secret_credential: str


def profiles_path() -> Path:
    override = os.environ.get(PROFILES_ENV_VAR)
    return Path(override) if override else DEFAULT_PROFILES_PATH


def _read_entries(path: Path | None) -> dict[str, object]:
    """Read the data file and return its profile entries, not yet validated."""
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
    except UnicodeDecodeError as exc:
        raise CfAccessError(f"profiles data file is not valid UTF-8: {exc}") from exc
    if not isinstance(raw, dict) or raw.get("version") != SCHEMA_VERSION:
        raise CfAccessError(
            f"profiles data must be an object with \"version\": {SCHEMA_VERSION}"
        )
    entries = raw.get("profiles")
    if not isinstance(entries, dict) or not entries:
        raise CfAccessError("profiles data must contain a non-empty \"profiles\" object")
    return entries


def load_profiles(path: Path | None = None) -> dict[str, Profile]:
    """Load and validate every profile. Raises CfAccessError on bad data."""
    return {
        name: _parse_profile(name, entry) for name, entry in _read_entries(path).items()
    }


def check_profiles(
    path: Path | None = None,
) -> tuple[dict[str, Profile], dict[str, str]]:
    """Validate each profile on its own. Return (valid profiles, errors by name)."""
    valid: dict[str, Profile] = {}
    errors: dict[str, str] = {}
    for name, entry in _read_entries(path).items():
        try:
            valid[name] = _parse_profile(name, entry)
        except CfAccessError as exc:
            errors[name] = str(exc)
    return valid, errors


def _parse_profile(name: str, entry: object) -> Profile:
    if not isinstance(entry, dict):
        raise CfAccessError(f"profile {name}: entry must be an object")
    auth = entry.get("auth")
    if not isinstance(auth, dict):
        raise CfAccessError(f"profile {name}: \"auth\" must be an object")
    allowed_hosts = entry.get("allowed_hosts")
    if not isinstance(allowed_hosts, list) or not allowed_hosts:
        raise CfAccessError(f"profile {name}: \"allowed_hosts\" must be a non-empty list")
    profile = Profile(
        name=name,
        base_url=str(entry.get("base_url", "")).rstrip("/"),
        allowed_hosts=tuple(str(h).lower() for h in allowed_hosts),
        client_id=str(auth.get("client_id", "")),
        client_secret_credential=str(auth.get("client_secret_credential", "")),
    )
    _validate_profile(profile)
    return profile


def _validate_profile(profile: Profile) -> None:
    # Error messages reach the model context. Never echo the auth values: a
    # user who mixes up the fields may have put the client secret there.
    try:
        parsed = urllib.parse.urlparse(profile.base_url)
        parsed.port  # Parsed lazily; raises ValueError when out of range.
    except ValueError as exc:
        raise CfAccessError(
            f"profile {profile.name}: base_url is not a valid URL"
        ) from exc
    if parsed.scheme != "https":
        raise CfAccessError(
            f"profile {profile.name}: base_url must use https, got {parsed.scheme!r}"
        )
    if parsed.username or parsed.password:
        raise CfAccessError(
            f"profile {profile.name}: base_url must not embed credentials"
        )
    if "?" in profile.base_url or "#" in profile.base_url:
        # Either one would swallow every request path appended to base_url.
        raise CfAccessError(
            f"profile {profile.name}: base_url must not contain a query or fragment"
        )
    host = (parsed.hostname or "").lower()
    if host not in profile.allowed_hosts:
        raise CfAccessError(
            f"profile {profile.name}: base_url host {host!r} is not in allowed_hosts"
        )
    for allowed in profile.allowed_hosts:
        if not _HOST_RE.fullmatch(allowed):
            raise CfAccessError(
                f"profile {profile.name}: allowed host {allowed!r} is not a DNS name"
            )
    if len(set(profile.allowed_hosts)) != len(profile.allowed_hosts):
        raise CfAccessError(f"profile {profile.name}: allowed_hosts has duplicates")
    if _CLIENT_SECRET_RE.fullmatch(profile.client_id):
        raise CfAccessError(
            f"profile {profile.name}: auth.client_id looks like a client secret. "
            "Remove it from the data file and rotate the service token's secret; "
            "the client ID usually ends in .access"
        )
    if not _CLIENT_ID_RE.fullmatch(profile.client_id) or profile.client_id.startswith(
        "custom."
    ):
        raise CfAccessError(
            f"profile {profile.name}: auth.client_id must be the service-token "
            "client ID value (an identifier, usually ending in .access)"
        )
    if not _CREDENTIAL_NAME_RE.fullmatch(profile.client_secret_credential):
        raise CfAccessError(
            f"profile {profile.name}: auth.client_secret_credential must be a "
            "registered credential name like custom.<provider>, never the "
            "secret itself"
        )


def get_profile(name: str, path: Path | None = None) -> Profile:
    """Load one profile. A mistake in another profile does not affect it."""
    entries = _read_entries(path)
    if name not in entries:
        known = ", ".join(sorted(entries))
        raise CfAccessError(f"unknown profile {name!r}; known profiles: {known}")
    return _parse_profile(name, entries[name])


def build_url(profile: Profile, path: str) -> str:
    if not path.startswith("/") or path.startswith("//"):
        raise CfAccessError(f"path must start with a single '/': {path!r}")
    if not _PATH_RE.fullmatch(path):
        raise CfAccessError(
            "path must be percent-encoded: spaces, '#', control and non-ASCII "
            f"characters are not allowed: {path!r}"
        )
    url = profile.base_url + path
    parsed = urllib.parse.urlparse(url)
    if (parsed.hostname or "").lower() not in profile.allowed_hosts:
        raise CfAccessError(f"refusing request to unlisted host in {url!r}")
    return url


def _check_header(name: str, value: str) -> None:
    lowered = name.lower()
    if lowered in _RESERVED_HEADERS or lowered.startswith(_RESERVED_HEADER_PREFIX):
        raise CfAccessError(f"header {name!r} is reserved and cannot be set")
    if not _HEADER_NAME_RE.fullmatch(name) or not _HEADER_VALUE_RE.fullmatch(value):
        # The value stays out of the message, in case it is a key.
        raise CfAccessError(
            f"header {name!r} is not valid: names are HTTP tokens and values "
            "are printable ASCII"
        )


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Name only the host: the rest of a login URL can carry tokens.
        host = urllib.parse.urlsplit(newurl).hostname
        raise CfAccessError(
            "redirect refused on an authenticated Cloudflare Access request "
            f"(HTTP {code} to host {host}); "
            "a redirect usually means the Service Auth policy did not accept "
            "the service token"
        )


def request(
    profile: Profile,
    method: str,
    path: str,
    *,
    json_body: object | None = None,
    body: bytes | None = None,
    headers: Mapping[str, str] | None = None,
    timeout: float = 60.0,
) -> tuple[int, dict[str, str], bytes]:
    """Send one authenticated request and return (status, headers, body).

    Pass json_body for JSON, or body for raw bytes of any type; raw bytes are
    sent as application/octet-stream unless headers names a Content-Type.
    headers adds to or replaces the defaults, except for reserved headers.

    HTTP error statuses are returned, not raised, so callers can report the
    service's own error body. Transport errors raise CfAccessError.
    """
    url = build_url(profile, path)
    if json_body is not None and body is not None:
        raise CfAccessError("pass json_body or body, not both")
    sent_headers = {
        "Accept": "application/json",
        "User-Agent": "muse-cloudflare-access-connector/1.0",
    }
    data = body
    if json_body is not None:
        data = json.dumps(json_body).encode("utf-8")
        sent_headers["Content-Type"] = "application/json"
    elif body is not None:
        sent_headers["Content-Type"] = "application/octet-stream"
    req = urllib.request.Request(url, data=data, headers=sent_headers, method=method)
    for name, value in (headers or {}).items():
        _check_header(name, value)
        req.add_header(name, value)  # Replaces a default whatever its case.
    req.add_header("CF-Access-Client-Id", profile.client_id)
    try:
        add_surrogate_to_request(
            req, profile.client_secret_credential, allowed_hosts=profile.allowed_hosts
        )
    except Exception as exc:  # Muse owns this helper and its exception types.
        raise CfAccessError(
            f"could not attach credential {profile.client_secret_credential}: {exc}"
        ) from exc
    # Keep urllib's default handlers, so the proxy and CA settings of the
    # environment still apply. Muse's egress may depend on them.
    opener = urllib.request.build_opener(_NoRedirect())
    try:
        with opener.open(req, timeout=timeout) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as exc:
        try:
            with exc:
                return exc.code, dict(exc.headers or {}), exc.read()
        except (OSError, http.client.HTTPException) as read_exc:
            raise CfAccessError(
                f"request to {url} failed: HTTP {exc.code}, then {read_exc}"
            ) from read_exc
    except (OSError, http.client.HTTPException) as exc:  # URLError is an OSError.
        raise CfAccessError(f"request to {url} failed: {exc}") from exc


def request_json(
    profile: Profile,
    method: str,
    path: str,
    *,
    json_body: object | None = None,
    body: bytes | None = None,
    headers: Mapping[str, str] | None = None,
    timeout: float = 60.0,
) -> object:
    """Send a request and parse its JSON response. An empty body gives None."""
    status, _headers, reply = request(
        profile,
        method,
        path,
        json_body=json_body,
        body=body,
        headers=headers,
        timeout=timeout,
    )
    if not 200 <= status < 300:
        preview = reply[:500].decode("utf-8", errors="replace")
        raise CfAccessError(f"HTTP {status} from {path}: {preview}")
    if not reply.strip():
        return None
    try:
        return json.loads(reply.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CfAccessError(f"response from {path} was not JSON: {exc}") from exc
