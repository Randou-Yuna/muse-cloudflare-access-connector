# Design: code, data, and secrets

The code in this repository can be published as-is, because user data and
secrets are stored elsewhere. This document describes where each of them
lives and how a request uses them.

## Code

Code is everything tracked in this repository: the transport in
`bin/cf_access.py`, the generic CLI in `bin/cf-access.py`, the installer,
the connector doc, the service examples in `examples/`, and the tests. Code contains no hostnames, no credential names, and
no user-specific values. Updating code never touches user data:
`bin/install.py` overwrites code files and leaves the data file alone.

## Data

Data is one JSON file, `profiles.json`, created by the user in the
install folder. This repository tracks `profiles.example.json` as a
starting point and ignores `profiles.json`. Each profile names a service behind
Cloudflare Access:

```json
{
  "version": 1,
  "profiles": {
    "example-service": {
      "base_url": "https://service.example.com",
      "allowed_hosts": ["service.example.com"],
      "auth": {
        "client_id": "00000000000000000000000000000000.access",
        "client_secret_credential": "custom.cloudflare-access-example-service-client-secret"
      }
    }
  }
}
```

The data file holds the client ID, which is an identifier that cannot
authenticate on its own, plus the name of the credential holding the
client secret. The secret value never enters the data file.

There is no database. Helpers read the file at process start, validate
it, make one request or a few, and exit without writing it back.

## Secrets

The client secret lives only in Muse's secure credential store. A
Cloudflare Access service token is a client ID and a client secret sent
as two headers. Muse's egress refuses a request that matches multiple
credential surrogates (`credential_ambiguity`, verified 2027-01-01), so
each profile registers exactly one credential:

- `custom_header:CF-Access-Client-Secret` for the client secret

The credential is bound to the profile's `allowed_hosts` at
registration. Helpers receive a placeholder for it, the `hsurr:`
surrogate. Muse's egress replaces the placeholder with the real secret
only on approved HTTPS requests to registered hosts.

The client ID travels as a plain header from the data file. Redirects
are refused, so the secret cannot be carried to a different host.

## Layers

```text
service helper (optional, per service)   bin/<name>.py
generic CLI (any profile, any path)      bin/cf-access.py
transport (Access auth, guards)          bin/cf_access.py
data (user-owned, untracked)             profiles.json
secret (Muse credential store)           one credential per profile
```

A new service behind Access needs only a data entry and one credential
registration, and the generic CLI can then call it. Add a dedicated
helper when the service needs named commands. See
[new-service.md](new-service.md).

The core contains no knowledge of any service. Service knowledge lives in
`examples/<name>/`, and the installer copies an example only when asked,
or when it is already installed. Helpers depend on the transport, and the
transport does not depend on any helper.
