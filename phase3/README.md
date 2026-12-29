# Phase 3a：资产 ID 互换（客户端请求改写 + 主动重加密）

真机已验证：代理把 `assetdelivery.roblox.com` 的资产 ID 改写后，Roblox 客户端会下载并使用替换资产（实测默认动画包 ID 互换，角色动作改变，同一动作包的其他玩家同样生效）。

## 功能

- 处理 `assetdelivery.roblox.com`：
  - `POST /v1|v2|v3/assets/batch`：解密（gzip）JSON，按规则替换 `assetId`，重新 gzip、更新 `Content-Length` 后重新加密发给上游。
  - `GET /v1|v2/asset?id=<id>`、`/v1|v2/assetId/<id>`：直接改写 URL 里的资产 ID。
- 服务器→客户端仍原样透传（ID 互换不需要改响应）。
- 规则来源：
  - 规则文件，默认 `/data/local/tmp/fl_rules.txt`，每行 `OLD:NEW`（支持空格 / `->`，`#` 注释）；启动时代理读取。
  - `--rules PATH` 指定其它文件。
  - `--replace OLD:NEW`（可重复，命令行优先）。
  - `--auto-swap`：测试用，自动互换同 batch 里 JSON 形状相同的资产。
- 每个 batch 打印 `[batch] ... ids=[...]`，替换时打印 `[replace] ...`。

## 构建

```bash
bash ~/fleasion-android/scripts/build.sh
```

（脚本等价于依次执行 `patch_android.py` → `upgrade_transparent.py` → `upgrade_phase3.py` → `cargo build --release --bin splice_probe` → `su cp` 到 `/data/local/tmp/splice_probe`。如果 `~/fleasion-android` 刚更新过，先 `cd ~/fleasion-android && git pull`。）

## 运行

```bash
su -c 'settings put global http_proxy :0'
RUID=$(su -c 'pm list packages -U | grep -m1 "com.roblox.client"' | sed 's/.*uid://; s/[^0-9]//g')
su -c 'ip rule add uidrange 0-0 lookup tun0 priority 10000'
su -c "iptables -t nat -A OUTPUT -m owner --uid-owner $RUID -p tcp --dport 443 -j REDIRECT --to-ports 8899"
su -c '/data/local/tmp/splice_probe --transparent'
```

测试完按 `Ctrl+C`，然后：

```bash
su -c "iptables -t nat -D OUTPUT -m owner --uid-owner $RUID -p tcp --dport 443 -j REDIRECT --to-ports 8899"
su -c 'ip rule del priority 10000'
```

## 规则文件示例

见 `phase3/rules.example.txt`：

```
# OLD_ID:NEW_ID
507766388:507766951
```

创建后复制到默认路径：

```bash
cat > ~/fl_rules.txt <<'RULES'
507766388:507766951
RULES
su -c 'cp /data/data/com.termux/files/home/fl_rules.txt /data/local/tmp/fl_rules.txt'
```

## 已知限制

- `/v3/assets/prewarm` SSE 事件流暂未过滤；被 prewarm 预下载的资产可能绕过 batch 改写。
- 规则在启动时读取，修改规则后要重启代理。
- ID 规则需要新旧 ID 同类型，否则客户端可能加载失败。
- 客户端缓存（`rbx-storage.db`）可能保留旧映射。

## 下一步（Phase 3b）

本地文件/URL 替换：需要主动改写服务器→客户端响应（HTTP/1.1 chunked/gzip 响应改写）、拦截 CDN 下载，并做 Roblox 资产格式转换（贴图/网格/音频等，可复用 `libfleasion` Rust 模块）。
