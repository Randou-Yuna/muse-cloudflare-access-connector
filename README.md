# Muse Cloudflare Access Connector

This connector lets your Muse assistant reach services that sit behind
Cloudflare Zero Trust Access, using a Cloudflare Access service token.
It is service-agnostic: SD WebUI is the worked example, and any other
Access-protected HTTP service works by adding a data entry.

Code and data are separate, and there is no database. The code in this
repository contains no hostnames and no credential names. Your services
live in one user-owned JSON file, `profiles.json`, which is never
tracked here. The service token values live only in Muse's secure
credential store. See [docs/design.md](docs/design.md) for the full
separation and [docs/setup.md](docs/setup.md) for setup steps.

## Quick start: let your Muse do it

Paste this prompt to your Muse and it will fetch this project and
configure everything. It walks you through the steps that require your
hands, creating the service token and entering it on the secure
credential pages.

```text
請幫我把 muse-cloudflare-access-connector 設定起來，讓你（我的 Muse）能透過 Cloudflare Zero Trust 的 service token 存取我的服務。

專案：https://github.com/Randou-Yuna/muse-cloudflare-access-connector

請依序進行：
1. 取得專案（git clone 或下載），先閱讀 README.md、docs/design.md、docs/setup.md 與 CONNECTOR.md，理解程式碼與資料分離的設計和安全規則。
2. 先問我服務的公開網址，並提醒我在 Cloudflare 建立 service token、把 Access application 的 policy 設為 Service Auth 並包含這組 token。提醒我不要把 client ID 或 client secret 貼進聊天室或任何檔案。
3. 執行 bin/install.py 安裝到 ~/workspace/custom-connectors/custom.cloudflare-access/，然後依我的服務改寫那裡的 profiles.json 資料檔。程式碼不要寫入我的網域或憑證名稱。
4. 把 client ID 寫進 profiles.json 的 auth.client_id，它是識別碼。用 Muse 的安全憑證流程註冊一個憑證，placement 是 custom_header:CF-Access-Client-Secret，hosts 是我的服務網域。我會在安全頁面輸入 client secret。
5. 驗證：cf-access.py profiles 列得出我的 profile，並用一個唯讀路徑成功呼叫我的服務。失敗時依 CONNECTOR.md 的錯誤處理分辨是 policy、token 還是註冊問題。
6. 全程遵守專案的安全規則。secret 只進 Muse 的安全憑證儲存，不進聊天、不進檔案、不進程式碼。profiles.json 只放憑證名稱，不放值。
```

## How it works

```text
service helper (optional)   bin/sd-webui.py
generic CLI                 bin/cf-access.py
transport                   bin/cf_access.py
data (yours, untracked)     profiles.json
secret (Muse store)         one credential per profile
```

- `bin/cf_access.py` is the transport. It loads and validates the data
  file, enforces HTTPS and the profile's host allowlist, attaches both
  service-token headers as credential surrogates, and refuses redirects.
- `bin/cf-access.py` is the generic CLI. It lists profiles and calls any
  path on any profile, so a new service works with only a data entry.
- `bin/sd-webui.py` is the example service helper for a Stable Diffusion
  WebUI or Forge server: probe, list resources, progress, interrupt, and
  txt2img with images saved to files.
- `bin/install.py` installs or updates code in the Muse
  custom-connectors folder and never overwrites your `profiles.json`.
- `profiles.example.json` and `examples/` show the data format. Your
  real `profiles.json` stays in the install folder and out of git.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

The tests run offline. They cover data loading and validation, URL
guards, and the installer's promise to preserve user data.

## License

GPL-3.0. See [LICENSE](LICENSE). Copyright © 2026 Yuna Randou.
