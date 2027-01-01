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
the client ID and client secret somewhere safe. Never paste the client
secret into chat or into any file. The client ID is an identifier and
goes into `profiles.json` in step 3.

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
`profiles.json` there from the example. To update, pull the clone and run
its `bin/install.py` again. It never overwrites your `profiles.json`.

Only the generic core is installed by default. To add a service example,
name it, such as `python3 bin/install.py --example sd-webui`. Later
updates refresh the examples that you installed.

## 3. Write your data

Edit `~/workspace/custom-connectors/custom.cloudflare-access/profiles.json`:

- Name the profile after the service.
- Set `base_url` to the service's public URL, such as
  `https://service.example.com`, without a query or fragment.
- Set `allowed_hosts` to the service's public hostname.
- Set `auth.client_id` to the service token's client ID.
- Set `auth.client_secret_credential` to the name of the credential that
  will hold the client secret. The convention is
  `custom.cloudflare-access-<profile>-client-secret`.

List every hostname this token should reach in `allowed_hosts` now. A
profile calls only the host in its `base_url`, so each further service
needs its own profile, as described in [new-service.md](new-service.md). The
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
credential store without passing through chat or files. You register one
credential per profile, because Muse's egress refuses a request that
matches multiple credential surrogates.

## 5. Verify

```bash
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/cf-access.py profiles
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/cf-access.py request --profile <name> --method GET --path /health
```

Replace `/health` with a read-only path that your service serves behind
Access. The result tells you which part to check:

- A 200 response means that Access accepted the token and the service
  answered.
- A refused redirect usually means that the Service Auth policy is
  missing or does not include the token.
- A 401 or 403 can mean that the token pair is wrong, expired, revoked, or
  not included in the policy. The service itself can also return these
  statuses, so read the response body first.
