# Changelog

## Unreleased

- This is the initial Cloudflare Access service-token connector for Muse.
- Code, data and secrets are stored separately. The code is publishable,
  the user owns the `profiles.json` data file, and the client secret
  lives in Muse's secure credential store.
- A generic CLI calls any profile.
- SD WebUI is now an optional example in `examples/sd-webui/`, installed
  with `install.py --example sd-webui`. The installed path stays
  `bin/sd-webui.py`, and updates refresh it where it already exists.
- `docs/new-service.md` describes how to connect other services.
- `cf-access.py request` gains `--output-file`, `--body-file`, `--header`,
  `--include-headers` and the HEAD method. JSON over 100,000 characters is
  printed as a preview.
- `request` and `request_json` accept raw bodies and extra headers, and
  `request_json` returns `None` for an empty response.
- A broken profile no longer blocks the others. The `profiles` command
  lists it under `invalid_profiles`.
- Generated images stay saved on the SD WebUI server
  (`do_not_save_samples` and `do_not_save_grid` default to false).
- Requests carry an explicit User-Agent, so Cloudflare's
  browser-signature check does not answer Error 1010 before Access
  evaluates the token.
- Each profile registers one credential, for the client secret, because
  Muse's egress refuses requests that match multiple credential
  surrogates. The client ID is an identifier kept in the data file.
- Profile errors no longer echo `auth` values, and a client secret placed
  in `auth.client_id` is rejected instead of being sent and listed.
- `base_url` with a query or fragment is rejected, because it swallowed
  every request path. Paths with spaces, `#`, control or non-ASCII
  characters are rejected with a hint to percent-encode them.
- Interrupted responses, credential helper failures, and undecodable
  input files are reported as the documented JSON error instead of a traceback.
- JSON responses are recognized whatever the case of `Content-Type`.
- Refused redirects name the status and the target host.
- SD WebUI txt2img reports a failed `samples_format` restore, restores
  after a timed-out pin, and checks the output directory first.
- Running the installed copy of `install.py` on its own folder explains
  how to update instead of failing with a traceback.
