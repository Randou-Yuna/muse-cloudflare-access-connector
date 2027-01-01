# Cloudflare Access Service Token

- `custom.cloudflare-access` is the generic transport for services behind Cloudflare Zero Trust Access. It authenticates with a Cloudflare Access service token, sent as the `CF-Access-Client-Id` and `CF-Access-Client-Secret` headers, and it knows nothing about the service behind Access.

- Code and data are separate. The code in `bin/` contains no hostnames and no credential names. The data file `profiles.json` beside this doc names each service, its base URL, the hosts it may call, its service-token client ID, and the registered Muse credential that carries its client secret. The client ID is an identifier and cannot authenticate on its own. The secret value never enters the data file, and there is no database.

- The generic entry point is `python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/cf-access.py`. It lists profiles and calls any path on a profile through the authenticated transport. Service helpers such as `bin/sd-webui.py` are thin layers over the same transport.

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

- Never put the client secret, or any key, token, password or cookie, in this doc, a helper, the data file, a command argument, an environment variable or a log. Never ask the user to paste the secret in chat. The client ID is the one exception: it is an identifier and belongs in the data file.

- Keep redirects disabled on authenticated requests. The transport already refuses them.

- The transport sends its own `User-Agent`. Without one, Cloudflare's browser-signature check answers Python clients with Error 1010 before Access evaluates the token (verified 2027-01-01).

- On a 401 or 403, check the request first. Confirm both headers were attached, the host is registered on the secret credential, and the Access policy is Service Auth with this token included.

- Only when a request that carried the credential is still rejected, call `credentials.request_api_access` again with the same provider, placement and hosts, and `"reconnect": true`.

## Generic requests

- Call any path on a profile. The path must start with a single slash and stays on the profile's base URL host:

```text
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/cf-access.py request --profile <name> --method GET --path /health
```

- Send a JSON body from a file or from stdin. Keep request bodies in files, not in command arguments:

```text
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/cf-access.py request --profile <name> --method POST --path /api/items --json-file ~/workspace/request.json
```

- The output is one JSON object with the HTTP status and the parsed body when the service returns JSON. A non-JSON body returns as truncated text.

## SD WebUI example helper

- `bin/sd-webui.py` is the worked example of a service layer, for a Stable Diffusion WebUI or Forge server behind Access. It reads the `sd-webui` profile by default and accepts `--profile` for another name:

```text
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/sd-webui.py probe
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/sd-webui.py list models
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/sd-webui.py progress
```

- Generate from a request JSON file. This changes server state and blocks until generation finishes. It pins PNG output for the request, restores other override settings afterwards, writes decoded images and metadata under the output directory, and prints only the path manifest:

```text
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/sd-webui.py txt2img --request-file ~/workspace/sd-webui/request.json --output-dir ~/workspace/sd-webui/generated
```

- Interrupt or skip the current job. Interrupt is cooperative and the pending txt2img call returns a partial result:

```text
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/sd-webui.py interrupt
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/sd-webui.py interrupt --skip
```

## Recover from errors

- A refused redirect means Access did not accept the service token. Check the Service Auth policy before touching the credentials.

- HTTP 401 or 403 with both headers attached means the token pair is wrong, expired, revoked, or not included in the policy. Confirm with the user before re-registering either half.

- A profiles data error names the profile and the field. Fix the data file, not the code.

- After a failed or timed-out change, check the current state with a read before trying again, because the first request may have completed.

## Limits

- The transport calls only HTTPS hosts named in a profile, and Muse swaps the secret in only for hosts registered on the credential. A profile host that is not registered on the secret credential will fail.

- One secret credential serves only the hosts registered on it. A different service token, or the same token reaching a new host, needs its own registration.

- Helpers are stateless one-shot processes. Anything that needs a listener, a schedule, or stored state belongs in the service's own helper or skill, not in this transport.

## Related skills

- Use `muse.skill_search` to find other skills and `muse.connector_search` to find other connectors.
