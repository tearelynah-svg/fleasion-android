# Phase 2a：本地 CONNECT 代理 + TLS splice 解密探测

Phase 1 已确认可以在 root 手机上扫描到 Roblox 的 TLS 1.3 会话密钥；代理探测确认 Roblox 使用 Android 系统 HTTP 代理（`CONNECT host:443 HTTP/1.1`）。

本阶段在手机上跑一个显式 HTTP 代理（默认 `127.0.0.1:8899`）：

- 接受 Roblox 发来的 `CONNECT`，连接真实 Roblox 服务器，双向原样转发 TLS 记录；
- 解析 ClientHello / ServerHello，从 Roblox 进程扫描这个连接的 TLS 1.3 密钥；
- 被动解密 `assetdelivery.roblox.com`、`fts.rbxcdn.com`、`contentdelivery.roblox.com` 的应用数据并打印摘要、保存解密流（**暂不改写任何内容**）。可用 `--hosts host1,host2` 覆盖主机列表。

## 更新代码并编译

```bash
cd ~/fleasion-android && git pull
python3 ~/fleasion-android/phase1/patch_android.py ~/Fleasion
cd ~/Fleasion/libfleasion
cargo build --release --bin splice_probe
```

复制到 `/data/local/tmp`：

```bash
su -c 'cp /data/data/com.termux/files/home/Fleasion/libfleasion/target/release/splice_probe /data/local/tmp/splice_probe; chmod 755 /data/local/tmp/splice_probe'
```

## 运行

1. 先把 Roblox 从后台划掉（彻底关闭）。
2. 打开系统 HTTP 代理（Termux 里）：

```bash
su -c 'settings put global http_proxy 127.0.0.1:8899; settings get global http_proxy'
```

确认输出是 `127.0.0.1:8899`。

3. （建议）先 `termux-wake-lock`，避免切到 Roblox 后 Termux 被系统冻结。
4. 启动代理（需要 root 读 Roblox 进程内存）：

```bash
su -c /data/local/tmp/splice_probe
```

5. 切到 Roblox，打开 App、登录、进主界面/商城/换装/进任意游戏，让它加载 20–30 秒资产。
6. 回到 Termux 看输出；测试完 `Ctrl+C` 停掉代理，并清掉系统代理：

```bash
su -c 'settings put global http_proxy :0; settings get global http_proxy'
```

## 期望输出

```
[splice] listening 127.0.0.1:8899 hosts=["assetdelivery.roblox.com", ...]
[splice] CONNECT assetdelivery.roblox.com:443 id=1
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

解密流文件保存在 `/data/local/tmp/fl_splice/conn<id>_<host>_{client,server}.bin`（每方向最多 512 KiB，供后续 HTTP/2 解析用）。
