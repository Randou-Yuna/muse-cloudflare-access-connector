#!/usr/bin/env python3
"""Generic CLI for any profile in the Cloudflare Access connector.

This is the service-agnostic entry point. It can call any path on a
profile's base URL through the authenticated transport, so a new service
behind Cloudflare Access works with only a data entry, before anyone
writes a dedicated helper for it.

Commands print one JSON object.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cf_access import CfAccessError, check_profiles, get_profile, request  # noqa: E402

MAX_BODY_PREVIEW = 20000
# JSON is returned whole up to this many characters, which still fits in the
# model context, and as a preview beyond it.
MAX_JSON_BODY = 100000
OUTPUT_FILE_HINT = "use --output-file to save the complete, unchanged body"
# Access sets its session JWT as a cookie.
HIDDEN_RESPONSE_HEADERS = {"set-cookie"}


def cmd_profiles(_args) -> object:
    valid, errors = check_profiles()
    if not valid:
        raise CfAccessError("; ".join(errors.values()))
    result: dict[str, object] = {
        "profiles": [
            {
                "name": p.name,
                "base_url": p.base_url,
                "allowed_hosts": list(p.allowed_hosts),
                "client_id": p.client_id,
                "client_secret_credential": p.client_secret_credential,
            }
            for p in valid.values()
        ]
    }
    if errors:
        result["invalid_profiles"] = errors
    return result


def parse_headers(values: list[str]) -> dict[str, str]:
    headers = {}
    for value in values:
        name, separator, content = value.partition(":")
        if not separator:
            raise CfAccessError("--header must look like 'Name: value'")
        headers[name.strip()] = content.strip()
    return headers


def reserve_output(value: str) -> Path:
    """Check the output path before the request, which may change the service."""
    path = Path(value).expanduser().resolve()
    if path.exists():
        raise CfAccessError(f"output file already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def cmd_request(args) -> object:
    profile = get_profile(args.profile)
    json_body = body_bytes = None
    if args.json_file:
        json_body = json.loads(Path(args.json_file).read_text(encoding="utf-8"))
    elif args.json_stdin:
        json_body = json.loads(sys.stdin.read())
    elif args.body_file:
        body_bytes = Path(args.body_file).read_bytes()
    request_headers = parse_headers(args.header)
    output_file = None
    if args.output_file:
        output_file = reserve_output(args.output_file)
        if "accept" not in {name.lower() for name in request_headers}:
            request_headers["Accept"] = "*/*"
    status, headers, body = request(
        profile,
        args.method,
        args.path,
        json_body=json_body,
        body=body_bytes,
        headers=request_headers,
        timeout=args.timeout,
    )
    result: dict[str, object] = {"status": status}
    if args.include_headers:
        result["headers"] = {
            k: v for k, v in headers.items() if k.lower() not in HIDDEN_RESPONSE_HEADERS
        }
    # Header names are case-insensitive, but this is a plain dict.
    content_type = next(
        (v for k, v in headers.items() if k.lower() == "content-type"), ""
    )
    if output_file and 200 <= status < 300:
        with output_file.open("xb") as file:
            file.write(body)
        result["output_file"] = str(output_file)
        result["bytes"] = len(body)
        result["content_type"] = content_type
        return result
    # An error body is always printed, because it explains the failure.
    return result | describe_body(body, content_type)


def describe_body(body: bytes, content_type: str) -> dict[str, object]:
    text = body.decode("utf-8", errors="replace")
    if "json" in content_type and len(text) <= MAX_JSON_BODY:
        try:
            return {"body": json.loads(text)}
        except json.JSONDecodeError:
            pass
    result: dict[str, object] = {"body_text": text[:MAX_BODY_PREVIEW]}
    if len(text) > MAX_BODY_PREVIEW:
        result["body_truncated"] = True
        result["hint"] = OUTPUT_FILE_HINT
    elif "\ufffd" in text:  # Binary data, or text in another encoding.
        result["hint"] = OUTPUT_FILE_HINT
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("profiles").set_defaults(func=cmd_profiles)
    request_parser = sub.add_parser("request")
    request_parser.add_argument("--profile", required=True)
    request_parser.add_argument(
        "--method", default="GET", choices=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"]
    )
    request_parser.add_argument("--path", required=True, help="path starting with /")
    body_group = request_parser.add_mutually_exclusive_group()
    body_group.add_argument("--json-file")
    body_group.add_argument("--json-stdin", action="store_true")
    body_group.add_argument(
        "--body-file", help="send this file unchanged; set its type with --header"
    )
    request_parser.add_argument(
        "--header",
        action="append",
        default=[],
        metavar="'NAME: VALUE'",
        help="extra request header, repeatable; never put a secret here",
    )
    request_parser.add_argument(
        "--output-file", help="save a successful response body to this new file"
    )
    request_parser.add_argument(
        "--include-headers", action="store_true", help="also print response headers"
    )
    request_parser.add_argument("--timeout", type=float, default=60.0)
    request_parser.set_defaults(func=cmd_request)
    args = parser.parse_args()
    try:
        print(json.dumps(args.func(args), ensure_ascii=False))
        return 0
    except (CfAccessError, OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
