# Phase 3a：资产 ID 互换（改客户端请求 + 主动重加密）

Phase 2 已验证：加速器开启时，用 `iptables` 把 Roblox UID 的 TCP 443 重定向到本地 `splice_probe --transparent`，配合 `ip rule ... uidrange 0-0 lookup tun0 priority 10000` 让代理上游也走加速器，能解出 `assetdelivery.roblox.com` 的 HTTP/1.1 `/v3/assets/batch` 请求（gzip JSON），以及 `apis.roblox.com` 的 HTTP/1.1 / HTTP/2。

Phase 3a 在客户端→服务器方向做主动改写：
- 解密客户端 TLS 1.3 应用数据 → 按 HTTP/1.1 重组请求 → 对 `assetdelivery.roblox.com` 的 `POST /v3/assets/batch`（gzip JSON）解析 → 把 `assetId` 按规则替换或自动互换 → 重新 gzip、更新 `Content-Length` → 用 client traffic secret 重新加密发给上游。
- 服务器→客户端方向仍然原样透传（ID 互换不需要改响应）。
- `--replace OLD:NEW`（可重复）指定精确替换；`--auto-swap` 会在每个 batch 里找两条 JSON 形状相同（除 requestId/assetId 外字段一致）的资产自动互换，用于测试。
- 每次 batch 都会打印 `[batch] ... ids=[...]`，方便后续挑同类型的两个 ID。

## 编译

```bash
cd ~/fleasion-android && git pull
python3 ~/fleasion-android/phase1/patch_android.py ~/Fleasion
python3 ~/fleasion-android/phase2/upgrade_transparent.py ~/Fleasion/libfleasion/src/bin/splice_probe.rs
python3 ~/fleasion-android/phase3/upgrade_phase3.py ~/Fleasion/libfleasion/src/bin/splice_probe.rs
cd ~/Fleasion/libfleasion
cargo build --release --bin splice_probe
su -c 'cp /data/data/com.termux/files/home/Fleasion/libfleasion/target/release/splice_probe /data/local/tmp/splice_probe; chmod 755 /data/local/tmp/splice_probe'
```

## 运行（加速器开着，VPN 关掉）

```bash
su -c 'settings put global http_proxy :0'
su -c 'ip rule add uidrange 0-0 lookup tun0 priority 10000'
RUID=$(su -c 'pm list packages -U | grep -m1 "com.roblox.client"' | sed 's/.*uid://; s/[^0-9]//g')
echo "Roblox UID = [$RUID]"
su -c "iptables -t nat -A OUTPUT -m owner --uid-owner $RUID -p tcp --dport 443 -j REDIRECT --to-ports 8899"
su -c '/data/local/tmp/splice_probe --transparent --auto-swap'
```

打开 Roblox、进入游戏/商城，操作 20–30 秒。然后回 Termux `Ctrl+C`，清理：

```bash
su -c "iptables -t nat -D OUTPUT -m owner --uid-owner $RUID -p tcp --dport 443 -j REDIRECT --to-ports 8899"
su -c 'ip rule del priority 10000'
```

## 期望日志

```
[splice] transparent CONNECT assetdelivery.roblox.com:443 id=...
[splice] assetdelivery.roblox.com handshake cipher=0x1302 client_random=...
[splice] assetdelivery.roblox.com keys found for ...
[batch] assetdelivery.roblox.com entries=... ids=[...]
[auto-swap] 123456 <-> 789012 (same batch shape)
[replace] assetdelivery.roblox.com batch /v3/assets/batch: 2 asset id(s) rewritten
```

- 有 `[batch]` 但无 `[auto-swap]`：batch 里没有两条形状相同的资产，把 `[batch]` 日志发回来，用 `--replace OLD:NEW` 指定。
- 完全没有 `[batch]`：请求没走到批处理逻辑，检查日志里是否有 assetdelivery 的 `CLIENT plaintext`。
- 大量 `[proxy] connect ... failed`：`ip rule priority 10000` 是否漏了。

## 之后

- Phase 3b：本地文件/URL 替换（需要同时改写服务器响应、处理 CDN 下载）。
- 通用 `--replace` 规则文件、缓存清理、UI。
