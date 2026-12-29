# Phase 2：TLS splice 解密探测（显式代理 / 透明模式）

Phase 1 已确认可以在 root 手机上扫描到 Roblox 的 TLS 1.3 会话密钥；代理探测确认 Roblox 使用 Android 系统 HTTP 代理（`CONNECT host:443 HTTP/1.1`）。

本阶段的 `splice_probe` 支持两种模式：

- **默认（显式 CONNECT）**：监听 `127.0.0.1:8899`，Roblox 通过系统 `http_proxy` 发来 `CONNECT`。适合不开启加速器时调试。
- **`--transparent`（透明模式，配合加速器）**：不需要系统代理。配合 root 的 iptables 规则把 Roblox 的 TCP 443 重定向到 `127.0.0.1:8899`，代理从 ClientHello 的 SNI 取主机名并连接上游。**加速器可以保持开启**（加速器占用 VPN 槽，iptables 重定向不占 VPN）。

两种模式都只做：解析 ClientHello / ServerHello、从 Roblox 进程扫描该连接的 TLS 1.3 密钥、**被动解密** `assetdelivery.roblox.com`、`fts.rbxcdn.com`、`contentdelivery.roblox.com` 的应用数据并打印摘要、保存解密流；**不改写任何内容**。可用 `--hosts host1,host2` 覆盖主机列表。

## 编译（透明模式）

```bash
cd ~/fleasion-android && git pull
python3 ~/fleasion-android/phase1/patch_android.py ~/Fleasion
python3 ~/fleasion-android/phase2/upgrade_transparent.py ~/Fleasion/libfleasion/src/bin/splice_probe.rs
cd ~/Fleasion/libfleasion
cargo build --release --bin splice_probe
su -c 'cp /data/data/com.termux/files/home/Fleasion/libfleasion/target/release/splice_probe /data/local/tmp/splice_probe; chmod 755 /data/local/tmp/splice_probe'
```

## 透明模式（加速器开着时）

确保系统代理已清掉、Roblox 已彻底关闭、加速器已开启：

```bash
su -c 'settings put global http_proxy :0; settings get global http_proxy'
RUID=$(su -c 'pm list packages -U | grep -m1 "com.roblox.client"' | sed 's/.*uid://; s/[^0-9]//g')
echo "Roblox UID = [$RUID]"
```

添加重定向规则（只拦 Roblox UID 的 TCP 443）：

```bash
su -c "iptables -t nat -A OUTPUT -m owner --uid-owner $RUID -p tcp --dport 443 -j REDIRECT --to-ports 8899"
```

启动透明代理（需要 root 读 Roblox 进程内存）：

```bash
su -c /data/local/tmp/splice_probe --transparent
```

打开 Roblox，登录、进主界面/商城/换装/进任意游戏 20–30 秒。然后回来 `Ctrl+C`，删规则：

```bash
su -c "iptables -t nat -D OUTPUT -m owner --uid-owner $RUID -p tcp --dport 443 -j REDIRECT --to-ports 8899"
```

### 上游加速

加速器只按 UID 把 Roblox（UID 10294）的流量送进 `tun0`；代理进程（root 或 Termux）自身的出站流量默认不走加速器。

- 如果日志里出现 `[proxy] connect assetdelivery.roblox.com:443 failed: ...`，说明代理上游连不上 Roblox，需要让代理上游也走加速器。可测试给 root 加路由规则：

```bash
su -c 'ip rule add uidrange 0-0 lookup tun0 priority 15000'
```

测完删除：

```bash
su -c 'ip rule del priority 15000'
```

- 如果上游能直连（日志继续出现 `[splice] ... handshake ...`、`keys found`），就不用加这条规则。

## 期望输出（透明模式）

```
[splice] listening 127.0.0.1:8899 mode=transparent hosts=["assetdelivery.roblox.com", ...]
[splice] transparent CONNECT assetdelivery.roblox.com:443 id=1
[splice] assetdelivery.roblox.com handshake cipher=0x1301 client_random=...
[splice] assetdelivery.roblox.com keys found for ...
[splice] assetdelivery.roblox.com CLIENT plaintext 24B: PRI * HTTP/2.0..SM..
[splice] assetdelivery.roblox.com HTTP/2 preface decrypted OK
[splice] assetdelivery.roblox.com SERVER plaintext ...B: ...
[splice] done id=1 host=assetdelivery.roblox.com client_plain=...B/...rec server_plain=...B/...rec
```

- 看到 `HTTP/2 preface decrypted OK`：TLS splice 解密成功。
- 只看到 `handshake` 但没有 `keys found`：把输出发回来，需要调扫描或等待逻辑。
- 看到 `TLS 1.2 secrets`：说明该连接是 TLS 1.2，需要再加 TLS 1.2 解密支持。
- `[proxy] bypass <host>`：该 SNI 不在目标列表里，已原样转发。

解密流文件保存在 `/data/local/tmp/fl_splice/conn<id>_<host>_{client,server}.bin`（每方向最多 512 KiB，供后续 HTTP/2 解析用）。
