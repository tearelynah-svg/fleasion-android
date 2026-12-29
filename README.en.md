# Fleasion Android (Unofficial Root Port)

[中文](README.md) | **English**

An unofficial Android port of [Fleasion](https://github.com/fleasion/Fleasion): a local TLS 1.3 splice proxy that intercepts and rewrites Roblox HTTPS asset requests on a rooted Android phone, while Roblox keeps using the game accelerator (no extra VPN slot).

> This is not an official Fleasion project. It is based on and links against fleasion/Fleasion (GPL-3.0) and is released under GPL-3.0; see `LICENSE` and `NOTICE.md`.
> Roblox does not allow local asset replacement. Use at your own risk; local asset replacement may violate Roblox's Terms of Use and lead to account bans. Test with an alt account.

## Screenshots

![AK-47 skin replacement](docs/screenshots/ak47-skin.jpg)

![Knife model replacement](docs/screenshots/knife-model.jpg)

## Verified capabilities

Test device: Redmi K80 (arm64), PixelOS Android 17, SukiSU (KernelSU) root, Termux; Roblox package `com.roblox.client`.

- **Transparent TLS splice**: `iptables` redirects only Roblox UID's TCP 443 traffic to local port 8899. `ip rule ... uidrange 0-0 lookup tunX priority 10000` makes the proxy's own upstream traffic use the game accelerator too, so the accelerator and the proxy can run at the same time.
- **Official Fleasion cfg input**: reads `/data/local/tmp/fl_cfg.json` `replacement_rules` (including recursive `type:"group"` + `children`, skipping `enabled:false`, `mode`, `with_id`, `cdn_url`, `local_path`).
- **`mode:"id"` ID swaps**: rewrites `assetId` in `/v1|v2|v3/assets/batch` and the direct `/v1|v2/asset?id=` / `/v1|v2/assetId/<id>` endpoints. Verified on device: default R15 animation pack → Zombie Animation Pack, Kontra sound/gun/knife-icon swaps, T knife → bayonet.
- **Removal rules**: `mode:"id"` with `with_id` missing or `null`, or `mode:"remove"`. The batch request drops the entry and the server response gets an injected not-found error (v1/v2 and v3 formats). Verified on device: Kontra sleeves, arms, sniper circle, and skybox.
- **prewarm disabled**: `/v3/assets/prewarm` is rewritten to `/v3/assets/prewarm-disabled`, forcing asset lookups through batch responses where rules can match.
- **`mode:"cdn"` external URL replacement**: rewrites the asset's `location` / `locations[*].location` in the batch response to `cdn_url`. Note: on the test phone the accelerator occupies the VPN slot, so GitHub raw URLs are often unreachable without a VPN; GitHub-hosted CDN rules may not download in game. Directly reachable URLs can work.
- **`mode:"local"` local file replacement**: rewrites the batch response download URL to a proxy-owned address `https://<original CDN host>/__fleasion__/asset/<assetID>`, and serves the file at `local_path` when Roblox requests it (GET/HEAD supported; PNG/JPEG/WebP/GIF detected from bytes). It passes compile checks but has not been verified on device yet; it requires the CDN connection to use HTTP/1.1.
- **Legacy rules file**: `/data/local/tmp/fl_rules.txt` is still supported, one `OLD:NEW` per line (also space / `->`, `#` comments). The cfg file takes precedence when both exist.

## Build (Termux)

```bash
cd ~
git clone --depth 1 https://github.com/fleasion/Fleasion.git
git clone --depth 1 https://github.com/tearelynah-svg/fleasion-android.git
bash ~/fleasion-android/scripts/build.sh
```

`scripts/build.sh` runs: Android compile patches for Fleasion → generate transparent-mode source → generate Phase 3 rewrite source → `cargo build --release --bin splice_probe` → copy to `/data/local/tmp/splice_probe`.

Requirements: Termux `python rust clang git tsu`; the first build downloads crates. Changing the cfg does not require rebuilding.

## Usage

Prerequisites: root; **game accelerator ON, VPN OFF**; force-stop Roblox and reopen it.

### 1. Write the config

On startup the proxy looks for, in order:

1. `/data/local/tmp/fl_cfg.json` (official Fleasion cfg format, recommended)
2. `/data/local/tmp/fl_rules.txt` (legacy `OLD:NEW` format)

You can also pass `--cfg PATH` / `--rules PATH`.

Minimal cfg example (ID swap):

```json
{
  "replacement_rules": [
    {
      "name": "t knife to bayonet replace",
      "replace_ids": [112252457822091],
      "mode": "id",
      "enabled": true,
      "with_id": 102494180582003
    }
  ]
}
```

Copy it to the phone and start the proxy:

```bash
cat > ~/fl_cfg.json <<'JSON'
{
  "replacement_rules": [
    {
      "name": "t knife to bayonet replace",
      "replace_ids": [112252457822091],
      "mode": "id",
      "enabled": true,
      "with_id": 102494180582003
    }
  ]
}
JSON
su -c 'cp /data/data/com.termux/files/home/fl_cfg.json /data/local/tmp/fl_cfg.json'
```

More examples are in `examples/`.

### 2. Start / stop

```bash
bash ~/fleasion-android/scripts/start.sh
```

`start.sh` clears the system HTTP proxy, finds the Roblox UID, auto-detects `tunX` (skipping the built-in `tunl0`), adds `ip rule priority 10000` and the iptables REDIRECT rule, then runs `/data/local/tmp/splice_probe --transparent`.

Expected startup log (Kontra cfg):

```
[cfg] /data/local/tmp/fl_cfg.json: 10 replacement rule(s), 5 removal rule(s), 3 disabled, 6 cdn rule(s), 0 local rule(s), 0 unsupported
[rules] 23 replacement(s), 4 removal(s), 6 cdn rule(s), 0 local rule(s), auto_swap=false
[splice] listening 127.0.0.1:8899 mode=transparent ...
```

After testing, press `Ctrl+C` in Termux, then clean up routing and iptables:

```bash
bash ~/fleasion-android/scripts/stop.sh
```

### 3. Common log lines

| Log | Meaning |
| --- | --- |
| `[batch] assetdelivery.roblox.com entries=N ids=[...]` | Batch request captured (first 12 IDs only) |
| `[replace] assetdelivery.roblox.com batch /v3/assets/batch: N asset id(s) rewritten` | ID swap matched |
| `[replace] ... direct ...` or `[remove] ... direct ...` | Direct asset endpoint swap / removal approximation |
| `[remove] ... batch ...: N asset id(s) dropped [...]` | Removal rule dropped batch entries |
| `[remove] ... batch response: injected N not-found error(s) (v3=true)` | Injected not-found entries into batch response |
| `[remove] ... batch request had every entry removed; answered locally ...` | Entire batch removed; local response constructed |
| `[cdn/local] ... batch response: rewrote N asset download location(s)` | Download locations rewritten (cdn/local) |
| `[local] fts.rbxcdn.com served asset <id> from <path> (<n> bytes)` | local rule served a local file |
| `[prewarm] /v3/assets/prewarm -> disabled (force batch lookups)` | prewarm disabled |

### 4. CLI options

- `--transparent`: transparent mode (used by start.sh)
- `--cfg PATH`: official Fleasion cfg file
- `--rules PATH`: legacy rules file
- `--replace OLD:NEW`: add an ID swap from CLI (repeatable)
- `--remove OLD`: add a removal ID from CLI (repeatable)
- `--auto-swap`: test-only auto swap of two same-shaped assets in a batch (not recommended)
- `--hosts host1,host2` / `--port 8899` / `--out DIR`: target hosts, port, capture directory

## Official Fleasion cfg support

| Rule form | Behavior |
| --- | --- |
| `mode: "id"` + numeric `with_id` | ID swap (`with_id` must be > 80) |
| `mode: "id"` with missing/null `with_id` | Remove asset |
| `mode: "remove"` or legacy `"remove": true` | Remove asset |
| `mode: "cdn"` + `cdn_url` | Rewrite batch response download URL to external URL |
| `mode: "cdn"` with empty `cdn_url` | Treated as removal (Fleasion semantics) |
| `mode: "local"` + `local_path` | Proxy serves the local file |
| `mode: "local"` with empty `local_path` | Treated as removal (Fleasion semantics) |
| `enabled: false` | Skipped |
| `type: "group"` + `children` | Recursively expanded |

- `replace_ids` currently accepts **numeric asset IDs only** (> 80; numeric strings are accepted). Type names (e.g. `"Image"`, `"R15Animation"`), type IDs, `TexturePack` slots, `type:id` keys, `filters` and other advanced rules are not supported yet and are counted as `unsupported` in the log.
- If several rules match the same asset ID, **later rules override earlier ones** (same as Fleasion).
- `local_path`: absolute paths are preferred; `/m9.obj` or relative paths are first looked up under `/data/local/tmp/`.
- In logs, `[cfg]` counts rules while `[rules]` counts effective asset IDs; one rule can contain multiple `replace_ids` and groups are only organizational.

## Known limitations

- Active rewriting handles **HTTP/1.1** only; HTTP/2 connections (some `apis.roblox.com` connections) are passed through unchanged. `assetdelivery.roblox.com` was observed using HTTP/1.1; if CDN connections use HTTP/2, `mode:"local"` will not work.
- `mode:"cdn"` / `mode:"local"` currently work on batch responses only; direct `/v1|v2/asset` endpoints do not support cdn/local yet.
- Removal on direct asset endpoints is approximated by rewriting to a nonexistent asset ID so upstream returns 404; batch removal is a true drop + injected not-found response.
- CDN rules that depend on GitHub raw URLs may fail to download in a network where the accelerator is on and VPN is off.
- Rules are loaded once at startup; restart the proxy after changing the cfg (no rebuild needed).
- Roblox client caches may keep old mappings; restart Roblox (or clear cache if needed) after changing rules.
- Root is required; this project is for learning/research only. Follow Roblox's Terms of Use.

## Repository layout

- `phase1/scan_android.rs`, `phase1/patch_android.py`: TLS key scanner probe + Android build patches
- `phase2/splice_probe.rs`, `phase2/upgrade_transparent.py`: transparent TLS splice base proxy
- `phase3/upgrade_phase3.py` + `phase3/phase3_block.rs.gz.b64`: asset rewriting, removals, cdn, local and cfg parser (compressed source block expanded and inserted by the build script)
- `phase3/README.md`, `phase3/rules.example.txt`: Phase 3 documentation and legacy rules example
- `examples/`: official cfg examples (ID swap, removal, cdn, local)
- `docs/screenshots/`: real device screenshots
- `scripts/build.sh`: Termux one-click build and copy to `/data/local/tmp/splice_probe`
- `scripts/start.sh` / `stop.sh`: start/stop routing and proxy
- `scripts/diag.sh`: capture and cache diagnostics
- `scripts/fleasion_cfg_to_rules.py`: helper to convert official cfg to legacy `OLD:NEW` format (no longer required; the proxy reads cfg natively)
- `README.md`: Chinese README

## Development

The final source is generated by the patch chain (`phase2/splice_probe.rs` → `upgrade_transparent.py` → `upgrade_phase3.py`). `scripts/build.sh` regenerates it into `~/Fleasion/libfleasion/src/bin/splice_probe.rs`; the `phase2/splice_probe.rs` on GitHub is still the Phase 2 base version. The generated file can be merged back into a checked-in source file once the implementation is stable.

## License and credits

- This is an unofficial Android port experiment for [fleasion/Fleasion](https://github.com/fleasion/Fleasion) and is not affiliated with the Fleasion project.
- Fleasion is licensed under GNU GPL v3.0. The patches and linked code in this repository are also released under GPL-3.0; see `LICENSE` for the full text.
- Roblox is a trademark of Roblox Corporation. This project is not affiliated with Roblox.
