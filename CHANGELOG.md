# Changelog

## Unreleased

- Initial generic Cloudflare Access service-token connector for Muse.
- Code and data separation with no database: publishable code, a
  user-owned `profiles.json` data file, and secrets only in Muse's
  secure credential store.
- Generic CLI for any profile, plus an SD WebUI example service helper.
- Generated images stay saved on the SD WebUI server
  (`do_not_save_samples` and `do_not_save_grid` default to false).
- Explicit User-Agent, so Cloudflare's browser-signature check does
  not answer Error 1010 before Access evaluates the token.
- One registered credential per profile, for the client secret. The
  client ID is an identifier kept in the data file, because Muse's
  egress refuses requests matching multiple credential surrogates.
