# SD WebUI example

`profiles.example.json` in this folder is the data entry for a Stable
Diffusion WebUI or Forge server behind Cloudflare Access. Copy its
profile into your installed `profiles.json`, replace `sd.example.com`
with your service hostname in both `base_url` and `allowed_hosts`, set
`auth.client_id` to your service token's client ID, and register the
secret credential named there through Muse's secure credential flow.

Then verify and generate:

```bash
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/sd-webui.py probe
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/sd-webui.py list models
python3 ~/workspace/custom-connectors/custom.cloudflare-access/bin/sd-webui.py txt2img --request-file ~/workspace/sd-webui/request.json --output-dir ~/workspace/sd-webui/generated
```
