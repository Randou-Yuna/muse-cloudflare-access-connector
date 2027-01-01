# Connect a new service

Every service needs a data entry. A helper script is optional, and you can
add one later.

## What fits

The transport sends one HTTPS request and reads the complete response. This
covers REST APIs, file downloads, and raw uploads. These cases do not fit:

- WebSocket connections, server-sent events, and other streams that stay
  open do not work, because the transport waits for the end of the response.
- A service that needs its own secret API key or login in addition to
  Access does not work when that secret is also a Muse credential. Muse's
  egress refuses a request that matches two credentials. Let Access be the
  only login for that service, or use a service that allows this.
- Multipart form uploads have no built-in support. A helper can build the
  multipart body and send it as raw bytes.

## 1. Add a profile

Follow [setup.md](setup.md) to create the Access policy, add an entry to
`profiles.json`, and register the client secret.

One profile calls one hostname, the one in `base_url`. When one service
token reaches several services, add one profile for each service. Give all
of them the same `auth` values and the same complete `allowed_hosts` list,
so that they share one registered credential.

## 2. Call it with the generic CLI

Start with a read-only path:

```bash
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/cf-access.py request --profile <name> --path /health
```

These options cover services that do not speak plain JSON:

| Need | Option |
| --- | --- |
| Save a file or a large response | `--output-file <new file>` |
| Send a file of any type | `--body-file <file> --header 'Content-Type: text/csv'` |
| Send an extra header | `--header 'Name: value'`, repeatable |
| Read paging links or an ETag | `--include-headers` |

## 3. Add a helper when you need named commands

A helper is a script in the installed `bin/` folder, and updates leave your
own helpers alone. Start from this outline, which has one command, and
replace `my-service` and `/api/status` with your own names:

```python
#!/usr/bin/env python3
"""Helper for my-service on top of the cf_access transport."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cf_access import CfAccessError, get_profile, request_json


def cmd_status(args):
    return request_json(get_profile(args.profile), "GET", "/api/status")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", default="my-service")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status").set_defaults(func=cmd_status)
    args = parser.parse_args()
    try:
        print(json.dumps(args.func(args), ensure_ascii=False))
        return 0
    except (CfAccessError, OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
```

[examples/sd-webui/sd-webui.py](../examples/sd-webui/sd-webui.py) is a
complete helper with several commands. Keep these rules in your own:

- Import `get_profile`, `request` and `request_json` from `cf_access`, and
  send every request through them. They apply the host check, the redirect
  refusal and the credential.
- Take the profile name from `--profile`. Keep hostnames and credential
  names in `profiles.json`.
- Print one JSON object, and save large or binary results to files.
- Catch `CfAccessError`, `OSError` and `ValueError`, print
  `{"ok": false, "error": "..."}`, and exit with status 1.

`request` returns the status, the headers and the body as bytes, whatever
the status is. `request_json` raises `CfAccessError` for a status outside
200 to 299, and returns `None` for an empty body.

## 4. Publish it as an example

To share a helper through this repository, add `examples/<name>/` with
`<name>.py`, `README.md` and `profiles.example.json`. The installer then
offers it as `--example <name>`. Add tests to `tests/test_cf_access.py`.
