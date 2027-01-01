# Design: code, data, and secrets

This connector is built so it can be published as-is. Three kinds of
things exist, and they never mix.

## Code

Code is everything tracked in this repository: the transport in
`bin/cf_access.py`, the generic CLI in `bin/cf-access.py`, example
service helpers such as `bin/sd-webui.py`, the installer, the connector
doc, and the tests. Code contains no hostnames, no credential names, and
no user-specific values. Updating code never touches user data:
`bin/install.py` overwrites code files and leaves the data file alone.

## Data

Data is one JSON file, `profiles.json`, created by the user in the
install folder. It is not tracked in this repository; only
`profiles.example.json` is. Each profile names a service behind
Cloudflare Access:

```json
{
  "version": 1,
  "profiles": {
    "example-service": {
      "base_url": "https://service.example.com",
      "allowed_hosts": ["service.example.com"],
      "credentials": {
        "client_id": "custom.cloudflare-access-example-service-client-id",
        "client_secret": "custom.cloudflare-access-example-service-client-secret"
      }
    }
  }
}
```

The data file holds credential names, never credential values. There is
no database: helpers read the file at process start, validate it, make
one request or a few, and exit. Nothing is written back.

## Secrets

Secrets live only in Muse's secure credential store. A Cloudflare Access
service token is a client ID and a client secret sent as two headers.
One Muse API credential carries one header placement, so each profile
registers two credentials:

- `custom_header:CF-Access-Client-Id` for the client ID
- `custom_header:CF-Access-Client-Secret` for the client secret

Both are bound to the profile's `allowed_hosts` at registration. Helpers
receive `hsurr:` surrogates and Muse swaps in the real values only on
approved HTTPS requests to registered hosts. Redirects are refused, so a
credential cannot be carried to a different host.

## Layers

```text
service helper (optional, per service)   bin/sd-webui.py
generic CLI (any profile, any path)      bin/cf-access.py
transport (Access auth, guards)          bin/cf_access.py
data (user-owned, untracked)             profiles.json
secrets (Muse credential store)          two credentials per profile
```

A new service behind Access needs only a data entry and its two
credential registrations. The generic CLI can call it immediately. A
dedicated helper is added only when the service deserves named commands.
