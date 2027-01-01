# SD WebUI example

This example connects a Stable Diffusion WebUI or Forge server behind
Cloudflare Access.

## Set up

1. Run `python3 bin/install.py --example sd-webui` from a clone of the
   repository.
2. Copy the `sd-webui` profile from `profiles.example.json` in this folder
   into your installed `profiles.json`.
3. Replace `sd.example.com` with your service hostname in both `base_url`
   and `allowed_hosts`.
4. Set `auth.client_id` to your service token's client ID.
5. Register the credential named in `auth.client_secret_credential`, as
   described under Connect in [CONNECTOR.md](../../CONNECTOR.md).

## Look up state

The helper reads the `sd-webui` profile by default and accepts `--profile`
for another name:

```bash
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/sd-webui.py probe
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/sd-webui.py list models
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/sd-webui.py progress
```

## Generate

Generate from a request JSON file. The command blocks until generation
finishes, writes the decoded images and metadata under the output
directory, and prints only the path manifest:

```bash
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/sd-webui.py txt2img --request-file ~/workspace/sd-webui/request.json --output-dir ~/workspace/sd-webui/generated
```

- The server also keeps its own copy of each image, unless the request JSON
  sets `do_not_save_samples` and `do_not_save_grid` to true.
- Output is always PNG. When the server's own `samples_format` is another
  format, the helper changes that server-wide option during the generation
  and restores it afterwards, so run one generation at a time.
- A `warning` field in the output, or the same text in an error, means that
  restoring `samples_format` failed. Set the option back to the value named
  there.

## Interrupt

Interrupt or skip the current job. Interrupt is cooperative, and the
pending `txt2img` call returns a partial result:

```bash
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/sd-webui.py interrupt
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/sd-webui.py interrupt --skip
```
