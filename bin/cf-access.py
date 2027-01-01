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
from cf_access import CfAccessError, get_profile, load_profiles, request  # noqa: E402

MAX_BODY_PREVIEW = 20000


def cmd_profiles(_args) -> object:
    profiles = load_profiles()
    return {
        "profiles": [
            {
                "name": p.name,
                "base_url": p.base_url,
                "allowed_hosts": list(p.allowed_hosts),
                "client_id_credential": p.client_id_credential,
                "client_secret_credential": p.client_secret_credential,
            }
            for p in profiles.values()
        ]
    }


def cmd_request(args) -> object:
    profile = get_profile(args.profile)
    json_body = None
    if args.json_file:
        json_body = json.loads(Path(args.json_file).read_text(encoding="utf-8"))
    elif args.json_stdin:
        json_body = json.loads(sys.stdin.read())
    status, headers, body = request(
        profile, args.method, args.path, json_body=json_body, timeout=args.timeout
    )
    result: dict[str, object] = {"status": status}
    content_type = headers.get("Content-Type", "")
    text = body.decode("utf-8", errors="replace")
    if "json" in content_type:
        try:
            result["body"] = json.loads(text)
            return result
        except json.JSONDecodeError:
            pass
    result["body_text"] = text[:MAX_BODY_PREVIEW]
    if len(text) > MAX_BODY_PREVIEW:
        result["body_truncated"] = True
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("profiles").set_defaults(func=cmd_profiles)
    request_parser = sub.add_parser("request")
    request_parser.add_argument("--profile", required=True)
    request_parser.add_argument(
        "--method", default="GET", choices=["GET", "POST", "PUT", "PATCH", "DELETE"]
    )
    request_parser.add_argument("--path", required=True, help="path starting with /")
    body_group = request_parser.add_mutually_exclusive_group()
    body_group.add_argument("--json-file")
    body_group.add_argument("--json-stdin", action="store_true")
    request_parser.add_argument("--timeout", type=float, default=60.0)
    request_parser.set_defaults(func=cmd_request)
    args = parser.parse_args()
    try:
        print(json.dumps(args.func(args), ensure_ascii=False))
        return 0
    except (CfAccessError, OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
