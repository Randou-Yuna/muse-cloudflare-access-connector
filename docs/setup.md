# Setup

## Before you start

- The service is published through Cloudflare Zero Trust Access as a
  self-hosted application.
- You can create a service token and edit the application's policies in
  the Cloudflare dashboard.
- Muse is running and can create custom connectors.

## 1. Create the service token and policy

In the Cloudflare dashboard, go to Zero Trust, Access controls, Service
credentials, Service Tokens, and create a token for this connector. Copy
the client ID and client secret somewhere safe. Do not paste them into
chat or into any file in this project.

In the Access application for your service, add a policy with the
Service Auth action that includes this service token. Without that
policy, Access redirects requests to an identity provider login and this
connector refuses the redirect.

## 2. Install the code

```bash
git clone https://github.com/Randou-Yuna/muse-cloudflare-access-connector
cd muse-cloudflare-access-connector
python3 bin/install.py
```

This installs code into
`~/workspace/custom-connectors/custom.cloudflare-access/` and creates
`profiles.json` there from the example. Re-running the installer updates
code and never overwrites your `profiles.json`.

## 3. Write your data

Edit `~/workspace/custom-connectors/custom.cloudflare-access/profiles.json`.
Name the profile after the service, set `base_url` and `allowed_hosts`
to the service's public hostname, set `auth.client_id` to the service
token's client ID, and set `auth.client_secret_credential` to the
credential name that will hold the secret. The convention is
`custom.cloudflare-access-<profile>-client-secret`. The client ID is an
identifier and belongs in this data file. The client secret does not.

List every hostname this token should reach in `allowed_hosts` now. The
registered host list is fixed at credential setup, and adding a host
later means registering the credential again and re-entering the secret.

## 4. Register the secret credential

Ask Muse to register one credential through its secure credential
flow, using the profile data:

- Provider slug: `auth.client_secret_credential` without the `custom.`
  prefix.
- Scheme: `api_key`.
- Placement: `custom_header:CF-Access-Client-Secret`.
- Hosts: the profile's `allowed_hosts`.

Enter the client secret on the secure page. It goes to Muse's
credential store and never passes through chat or files. Only one
credential is registered because Muse's egress refuses a request that
matches multiple credential surrogates.

## 5. Verify

```bash
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/cf-access.py profiles
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/cf-access.py request --profile <name> --method GET --path /health
```

Use a read-only path your service actually serves. A 200 response proves
the token, the policy, and the credential registration. A refused
redirect means the Service Auth policy is missing or does not include
the token. A 401 or 403 means the token pair is wrong, expired, or not
included in the policy.
