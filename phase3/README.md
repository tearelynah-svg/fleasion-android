# Phase 3：资产改写（官方 cfg、ID 互换、移除、cdn、local）

真机已验证：ID 互换、移除规则、官方 Fleasion cfg 解析、prewarm 禁用。`mode:"cdn"` 与 `mode:"local"` 已实现并通过编译检查，其中 cdn 依赖外链可达性，local 尚未在真机验证。

## 功能

- **官方 Fleasion cfg**：默认读取 `/data/local/tmp/fl_cfg.json`（或 `--cfg PATH`）。支持 `replacement_rules`、`type:"group"`+`children` 递归、`enabled:false` 跳过、`mode`（`id` / `remove` / `cdn` / `local`）、`with_id`、`cdn_url`、`local_path`。`with_id` 缺失/null = 移除。
- **ID 互换**：改写 `assetdelivery.roblox.com` 的 `POST /v1|v2|v3/assets/batch`（gzip JSON）里 `assetId`，以及 `/v1|v2/asset?id=`、`/v1|v2/assetId/<id>` 直接接口。
- **移除**：batch 请求中删除条目，并在服务器响应里注入 not-found 错误（v1/v2 与 v3 各自格式）；整批被移除时本地构造响应。直接接口则改写为不存在的资产 ID，让上游返回 404。
- **cdn**：batch 响应中命中规则的资产，`location`/`locations[*].location` 改写为 cfg 的 `cdn_url`。
- **local**：batch 响应中命中规则的资产，下载地址改写为 `https://<原CDN主机>/__fleasion__/asset/<资产ID>`；代理在 `fts.rbxcdn.com` / `contentdelivery.roblox.com` 连接上返回 `local_path` 指向的文件。`local_path` 支持绝对路径，或先尝试 `/data/local/tmp/` 下的相对/便携路径。
- **prewarm 禁用**：`/v3/assets/prewarm` → `/v3/assets/prewarm-disabled`，强制资产走 batch 查询。
- **旧格式规则**：仍支持 `/data/local/tmp/fl_rules.txt`（`OLD:NEW`，默认只有 ID 互换）；cfg 优先。

## 构建与运行

```bash
bash ~/fleasion-android/scripts/build.sh
```

（等价于 `patch_android.py` → `upgrade_transparent.py` → `upgrade_phase3.py` → `cargo build --release --bin splice_probe` → 复制到 `/data/local/tmp/splice_probe`。）

```bash
bash ~/fleasion-android/scripts/start.sh
# Roblox 从后台划掉重开，进游戏；结束后 Ctrl+C
bash ~/fleasion-android/scripts/stop.sh
```

前提：加速器开启、VPN 关闭、root。启动时自动检测 `tunX`，添加 `ip rule priority 10000` 与 iptables REDIRECT。

## 配置示例

`examples/id-swap.json`：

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

`examples/removal.json`（`with_id` 留白 = 移除）：

```json
{
  "replacement_rules": [
    {
      "name": "remove sleeves",
      "replace_ids": [137678918346941],
      "mode": "id",
      "enabled": true
    }
  ]
}
```

`examples/cdn.json`：

```json
{
  "replacement_rules": [
    {
      "name": "remote model",
      "replace_ids": [116516415380887],
      "mode": "cdn",
      "enabled": true,
      "cdn_url": "https://example.com/model.obj"
    }
  ]
}
```

`examples/local.json`：

```json
{
  "replacement_rules": [
    {
      "name": "local model",
      "replace_ids": [116516415380887],
      "mode": "local",
      "enabled": true,
      "local_path": "/storage/emulated/0/Download/model.obj"
    }
  ]
}
```

写入并复制：

```bash
su -c 'cp /data/data/com.termux/files/home/fl_cfg.json /data/local/tmp/fl_cfg.json'
```

## 启动日志

```
[cfg] /data/local/tmp/fl_cfg.json: 10 replacement rule(s), 5 removal rule(s), 3 disabled, 6 cdn rule(s), 0 local rule(s), 0 unsupported
[rules] 23 replacement(s), 4 removal(s), 6 cdn rule(s), 0 local rule(s), auto_swap=false
```

说明：第一条是规则条数（一条规则可带多个 `replace_ids`），第二条是最终生效的资产 ID 数；后出现的规则覆盖先出现的。

## 关键日志

- `[batch] ... entries=N ids=[...]`：抓到 batch 请求（只打印前 12 个 ID）
- `[replace] ... batch ...: N asset id(s) rewritten`：ID 互换
- `[remove] ... batch ...: N asset id(s) dropped [...]`：移除丢弃条目
- `[remove] ... batch response: injected N not-found error(s)`：响应注入 not-found
- `[cdn/local] ... batch response: rewrote N asset download location(s)`：cdn/local 地址改写
- `[local] <host> served asset <id> from <path> (<n> bytes)`：local 文件返回
- `[local] warning: file not found: <path>`：cfg 中的本地文件不存在

## 已知限制

- 只主动改写 HTTP/1.1；HTTP/2 透传（`assetdelivery.roblox.com` 实测 HTTP/1.1）。
- cdn/local 仅在 batch 路径生效。
- 仅支持数字资产 ID（> 80）；类型名/类型 ID/TexturePack 槽位/`filters` 等暂不支持，计入 `unsupported`。
- 依赖 GitHub raw 的 cdn 规则在“加速器开、VPN 关”的网络里可能下载失败。
- 规则启动时读取，改规则后重启代理即可，无需重编译。
- 客户端缓存可能保留旧映射，必要时重启 Roblox 或清缓存。
