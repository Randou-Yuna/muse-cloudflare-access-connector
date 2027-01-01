# Cloudflare Access Service Token

- `custom.cloudflare-access` is the generic transport for services behind Cloudflare Zero Trust Access. It authenticates with a Cloudflare Access service token, sent as the `CF-Access-Client-Id` and `CF-Access-Client-Secret` headers, and it knows nothing about the service behind Access.

- Code and data are separate. The code in `bin/` contains no hostnames and no credential names. The data file `profiles.json` beside this doc names each service, its base URL, the hosts it may call, its service-token client ID, and the registered Muse credential that carries its client secret. The client ID is an identifier and cannot authenticate on its own. The secret value never enters the data file, and there is no database.

- The generic entry point is `python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/cf-access.py`. It lists profiles and calls any path on a profile through the authenticated transport. Service helpers are thin layers over the same transport.

## Connect

- Register one credential per profile, for the client secret. The provider slug is the profile's `auth.client_secret_credential` name without the `custom.` prefix, the scheme is `api_key`, the placement is `custom_header:CF-Access-Client-Secret`, and `api_hosts` is the profile's `allowed_hosts` list. Reuse those exact details to reconnect. The client ID travels as a plain header from the data file, because Muse's egress refuses a request that matches multiple credential surrogates, so a request carries exactly one surrogate.

- The Cloudflare Access application policy must use the Service Auth action and include this service token. Without that policy, Access redirects to an identity provider login and the transport refuses the redirect.

- The registered `api_hosts` list is fixed at setup. Adding another host for the same token later means registering the credential again and re-entering the secret, so name every host the token should reach before the first registration.

- Prove access with a harmless read before any change. List the profiles first, then call a read-only path on the service:

```text
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/cf-access.py profiles
```

## Credentials

- The registered connections hold the credentials. Helpers import `/opt/muse/skills/custom-connector-setup/bin/dynamic_credentials.py`, which returns an `hsurr:` surrogate and places it where the provider reads the key. Muse swaps in the real credential only on an approved request to a registered host.

- Never put the client secret, or any key, token, password or cookie, in this doc, a helper, the data file, a command argument, an environment variable or a log. Never ask the user to paste the secret in chat. The client ID is an identifier, so it belongs in the data file and may appear in chat.

- Keep redirects disabled on authenticated requests. The transport already refuses them.

- The transport sends its own `User-Agent`. Without one, Cloudflare's browser-signature check answers Python clients with Error 1010 before Access evaluates the token (verified 2027-01-01).

- On a 401 or 403, check the request first. Confirm both headers were attached, the host is registered on the secret credential, and the Access policy is Service Auth with this token included.

- Only when a request that carried the credential is still rejected, call `credentials.request_api_access` again with the same provider, placement and hosts, and `"reconnect": true`.

## Generic requests

- Call any path on a profile. The path must start with a single slash, must be percent-encoded, and stays on the profile's base URL host:

```text
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/cf-access.py request --profile <name> --method GET --path /health
```

- Send a JSON body from a file or from stdin. Keep request bodies out of command arguments:

```text
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/cf-access.py request --profile <name> --method POST --path /api/items --json-file ~/workspace/request.json
```

- The output is one JSON object with the HTTP status and the parsed body when the service returns JSON. Other bodies return as text. Text over 20,000 characters and JSON over 100,000 characters return as a 20,000-character preview with `body_truncated`.

- Save a file, an image or a large response with `--output-file`. The body is written unchanged, and only the path, size and content type are printed. The file must not exist yet. An error response is printed instead of saved:

```text
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/cf-access.py request --profile <name> --path /report.pdf --output-file ~/workspace/report.pdf
```

- Send a file of any type with `--body-file`, and name its type with `--header`. `--header` is repeatable and accepts other request headers as well. Never put a secret in it. The transport refuses `Authorization`, `Cookie`, `Host`, `CF-Access-*` and connection headers:

```text
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/cf-access.py request --profile <name> --method POST --path /import --body-file ~/workspace/data.csv --header 'Content-Type: text/csv'
```

- Add `--include-headers` to read response headers, such as paging links. `Set-Cookie` is left out, because Access puts a session token there.

## Service helpers

- A service can have its own helper script in `bin/`, with named commands on top of the same transport. Helpers are optional, and the generic CLI calls any service without one.

- An installed example is documented in `examples/<name>/README.md` beside this doc. Read that file before using its helper. No `examples/` folder means that only the core is installed.

## Recover from errors

- A refused redirect usually means that Access did not accept the service token. The error names the target host. Check the Service Auth policy before touching the credentials.

- HTTP 401 or 403 with both headers attached can mean that the token pair is wrong, expired, revoked, or not included in the policy. The service itself can also return these statuses, so read the response body first. Confirm with the user before re-registering the secret.

- A profiles data error names the profile and the field. Correct that field in `profiles.json`. The `profiles` command lists broken entries under `invalid_profiles`, and the other profiles keep working.

- After a failed or timed-out change, check the current state with a read before trying again, because the first request may have completed.

## Limits

- The transport calls only HTTPS hosts named in a profile, and Muse swaps the secret in only for hosts registered on the credential. A profile host that is not registered on the secret credential will fail.

- One profile calls only the host in its `base_url`. To reach several services with one service token, add one profile for each, with the same `auth` values and the same complete `allowed_hosts` list.

- One request carries one Muse credential, and Access uses it. A service that also needs its own secret from the Muse store is not supported.

- The transport reads one complete response. WebSocket connections and open-ended streams are not supported.

- One secret credential serves only the hosts registered on it. A different service token, or the same token reaching a new host, needs its own registration.

- Helpers are stateless one-shot processes. Anything that needs a listener, a schedule, or stored state belongs in the service's own helper or skill.

## Related skills

- Use `muse.skill_search` to find other skills and `muse.connector_search` to find other connectors.
