# Muse Cloudflare Access Connector

This connector lets your Muse assistant reach services that sit behind
Cloudflare Zero Trust Access, using a Cloudflare Access service token.
It is a generic core, and any HTTPS service that fits
[its limits](docs/new-service.md#what-fits) works once you add a data
entry for it. An optional example adds named commands for SD WebUI.

Code and data are separate, and there is no database. The code in this
repository contains no hostnames and no credential names. Your services
live in one user-owned JSON file, `profiles.json`, which is never
tracked here. That file also holds the client ID of each service token.
The client secret lives in Muse's secure credential store. See
[docs/design.md](docs/design.md) for the full separation and
[docs/setup.md](docs/setup.md) for setup steps.

## Quick start: let your Muse do it

Paste this prompt to your Muse, and it will fetch this project and
configure it. It walks you through the two steps you do yourself, which
are creating the service token and entering the client secret on the
secure credential page.

```text
請幫我把 muse-cloudflare-access-connector 設定起來，讓你（我的 Muse）能透過 Cloudflare Zero Trust 的 service token 存取我的服務。

專案：https://github.com/Randou-Yuna/muse-cloudflare-access-connector

請依序進行：
1. 取得專案（git clone 或下載），先閱讀 README.md、docs/design.md、docs/setup.md 與 CONNECTOR.md，了解程式碼與資料如何分離，以及有哪些安全規則。
2. 先問我服務的公開網址，再請我到 Cloudflare 建立 service token，並在 Access application 加上一項政策（policy），動作選 Service Auth，且包含這組 service token。提醒我不要把 client secret 貼進聊天室或任何檔案。client ID 是識別碼，我可以直接提供給你。
3. 執行 bin/install.py 安裝到 ~/workspace/custom-connectors/custom.cloudflare-access/。如果 examples/ 裡有我的服務，安裝時加上 --example 和該範例的資料夾名稱。然後依我的服務改寫該資料夾裡的 profiles.json。我的網域和憑證名稱只寫在這份資料檔，不要寫進程式碼。
4. 把 client ID 寫進 profiles.json 的 auth.client_id，再用 Muse 的安全憑證流程註冊一組憑證。scheme 是 api_key，placement 是 custom_header:CF-Access-Client-Secret，hosts 使用 profiles.json 的 allowed_hosts。我會在安全頁面輸入 client secret。
5. 執行 cf-access.py profiles，確認有列出我的 profile，再用一個唯讀路徑呼叫我的服務來驗證。如果呼叫失敗，請依 CONNECTOR.md 的 Recover from errors 一節，判斷問題出在政策、service token 還是憑證註冊。
6. 全程遵守專案的安全規則。client secret 只存放在 Muse 的安全憑證儲存區，profiles.json 裡只寫這組憑證的名稱。
```

## How it works

```text
service helper (optional)   bin/<name>.py
generic CLI                 bin/cf-access.py
transport                   bin/cf_access.py
data (yours, untracked)     profiles.json
secret (Muse store)         one credential per profile
```

- `bin/cf_access.py` is the transport. It loads and validates the data
  file, enforces HTTPS and the profile's host allowlist, sends the client
  ID as a plain header and the client secret as a credential surrogate,
  and refuses redirects.
- `bin/cf-access.py` is the generic CLI. It lists profiles and calls any
  path on any profile, so a new service works with only a data entry.
- `bin/install.py` installs or updates code in the Muse
  custom-connectors folder and never overwrites your `profiles.json`.
- `profiles.example.json` shows the data format. Your real
  `profiles.json` stays in the install folder and out of git.

## Examples

The installer adds an example when you name it, for instance
`python3 bin/install.py --example sd-webui`.

| Example | Service | Shows |
| --- | --- | --- |
| [sd-webui](examples/sd-webui/README.md) | Stable Diffusion WebUI or Forge | Long requests, images saved to files |

To connect something else, see [docs/new-service.md](docs/new-service.md).

## Tests

```bash
python3 -m unittest discover -s tests -v
```

The tests run offline, against a fake service on the loopback interface.
They cover data loading and validation, URL guards, the headers and the
credential call of each request, error output, and the example helpers.
They also check that the installer preserves user data.

## License

GPL-3.0. See [LICENSE](LICENSE). Copyright © 2026 Yuna Randou.
