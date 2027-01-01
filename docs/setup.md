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
git clone https://github.com/bot0419/muse-cloudflare-access-connector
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
to the service's public hostname, and set the two credential names. The
convention is `custom.cloudflare-access-<profile>-client-id` and
`custom.cloudflare-access-<profile>-client-secret`.

List every hostname this token should reach in `allowed_hosts` now. The
registered host list is fixed at credential setup, and adding a host
later means registering the pair again and re-entering both values.

## 4. Register the two credentials

Ask Muse to register the pair through its secure credential flow, using
the profile data:

- Provider slug: the credential name without the `custom.` prefix.
- Scheme: `api_key` for both.
- Placements: `custom_header:CF-Access-Client-Id` and
  `custom_header:CF-Access-Client-Secret`.
- Hosts: the profile's `allowed_hosts`.

Enter the client ID on the first secure page and the client secret on
the second. The values go to Muse's credential store and never pass
through chat or files.

## 5. Verify

```bash
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/cf-access.py profiles
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/cf-access.py request --profile <name> --method GET --path /health
```

Use a read-only path your service actually serves. A 200 response proves
the token, the policy, and both credential registrations. A refused
redirect means the Service Auth policy is missing or does not include
the token. A 401 or 403 means the token pair is wrong, expired, or not
included in the policy.
