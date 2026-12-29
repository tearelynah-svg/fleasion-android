# Fleasion Android（非官方 root 移植）

在 root 的 Android 手机上复刻 [Fleasion](https://github.com/fleasion/Fleasion) 的 Roblox 资产替换能力：本地 TLS splice 代理拦截 Roblox 的 HTTPS 资产请求，恢复/改写资产 ID 或内容，客户端照常走游戏加速器。

> 非 Fleasion 官方项目。本仓库基于/依赖 fleasion/Fleasion（GPL-3.0），按 GPL-3.0 发布，详见 `NOTICE.md`；完整 GPL-3.0 文本待补进本仓库 `LICENSE`（当前为占位链接）。
> Roblox 不允许本地资产替换；使用风险自负，可能被封号。建议小号测试。

## 当前状态（2026-12-29 真机验证）

目标设备：Redmi K80（arm64），PixelOS Android 17，SukiSU（KernelSU）root，Termux。

- **Phase 1（已完成）**：用 Fleasion 的 `libfleasion` keyscan 扫描 `com.roblox.client`，0.10s 扫到 8 条 TLS 1.3 连接密钥。
- **Phase 2（已完成）**：透明模式 TLS splice + `iptables` 重定向 Roblox 的 TCP 443 + `ip rule` 让代理上游走加速器 `tun0`；成功解密 `assetdelivery.roblox.com` 的 HTTP/1.1 请求、响应和 `apis.roblox.com` 的 HTTP/1.1/HTTP/2。
- **Phase 3a（已完成）**：客户端→服务器主动重加密，改写 `assetdelivery.roblox.com` 的资产 ID 请求（`/v1|v2|v3/assets/batch` 的 gzip JSON + `/v1|v2/asset`、`/v1|v2/assetId/<id>` 直接接口）。真机验证：默认动画包资产 ID 被互换，角色动作发生变化（包括使用同一动作包的其他玩家）。
- Phase 3b（未做）：本地文件/URL 替换（需要同时改写服务器响应、拦截 CDN、贴图/模型格式转换）。

## 构建（Termux）

```bash
cd ~
git clone --depth 1 https://github.com/fleasion/Fleasion.git
git clone --depth 1 https://github.com/tearelynah-svg/fleasion-android.git
bash ~/fleasion-android/scripts/build.sh
```

`scripts/build.sh` 会依次：给 Fleasion 打 Android 编译补丁 → 升级透明模式 → 升级 Phase 3a 改写 → `cargo build --release --bin splice_probe` → 复制到 `/data/local/tmp/splice_probe`。

依赖：Termux 的 `python rust clang git tsu`；首次编译需要联网下载 crates。

## 使用（加速器开着、VPN 关着）

准备规则文件（默认读取 `/data/local/tmp/fl_rules.txt`）：

```bash
cat > ~/fl_rules.txt <<'RULES'
# OLD_ID:NEW_ID
507766388:507766951
RULES
su -c 'cp /data/data/com.termux/files/home/fl_rules.txt /data/local/tmp/fl_rules.txt'
```

然后设置路由和重定向（`$RUID` 取 Roblox 的 UID）：

```bash
su -c 'settings put global http_proxy :0'
RUID=$(su -c 'pm list packages -U | grep -m1 "com.roblox.client"' | sed 's/.*uid://; s/[^0-9]//g')
echo "Roblox UID = [$RUID]"
su -c 'ip rule add uidrange 0-0 lookup tun0 priority 10000'
su -c "iptables -t nat -A OUTPUT -m owner --uid-owner $RUID -p tcp --dport 443 -j REDIRECT --to-ports 8899"
```

启动代理（规则在启动时加载）：

```bash
su -c '/data/local/tmp/splice_probe --transparent'
# 或指定规则文件：su -c '/data/local/tmp/splice_probe --transparent --rules /data/data/com.termux/files/home/fl_rules.txt'
```

打开 Roblox 进入游戏/商城等待生效。测完后在 Termux 按 `Ctrl+C`，再清理：

```bash
su -c "iptables -t nat -D OUTPUT -m owner --uid-owner $RUID -p tcp --dport 443 -j REDIRECT --to-ports 8899"
su -c 'ip rule del priority 10000'
```

常用参数：`--replace OLD:NEW`（可重复，命令行优先于规则文件）、`--rules PATH`、`--auto-swap`（测试用：自动互换同 batch 里 JSON 形状相同的资产，正式使用不建议）、`--hosts host1,host2`、`--port 8899`。

### 说明与限制

- 需要 root；需要加速器开启（`tun0`、按 Roblox UID 路由）并用 `ip rule ... uidrange 0-0 lookup tun0 priority 10000` 让代理上游也走加速器。
- 只处理 `assetdelivery.roblox.com`；其它主机原样透传。
- `/v3/assets/prewarm` SSE 事件流暂未过滤；如果某个资产被 prewarm 下载而不走 batch lookup，替换可能不生效。
- `--auto-swap` 会一次改很多资产，只用来看效果；正式使用请写显式规则。
- Roblox 客户端缓存（`rbx-storage.db`）可能保留旧映射；需要时清缓存或重启 Roblox。

## 目录

- `phase1/scan_android.rs`：Phase 1 密钥扫描探测程序
- `phase1/patch_android.py`：给 Fleasion 源码打 Android 编译补丁并安装 bin 文件
- `phase1/README.md`：Phase 1 步骤与验证记录
- `phase2/splice_probe.rs`：基础版（显式 CONNECT / 透明模式）TLS splice 代理源码
- `phase2/upgrade_transparent.py`：给基础版加透明模式
- `phase2/README.md`：Phase 2 说明
- `phase3/upgrade_phase3.py` + `phase3/phase3_block.rs.gz.b64`：给透明版加主动改写（压缩存放的源码块，脚本会解压并插入）
- `phase3/rules.example.txt`：显式规则示例
- `phase3/README.md`：Phase 3a 说明
- `scripts/build.sh`：Termux 一键构建 + 复制到 `/data/local/tmp`

## 开发流程备注

当前代码通过“补丁脚本链”生成最终源码（`base → transparent → phase3`），GitHub 上的 `phase2/splice_probe.rs` 仍是最初的 Phase 2a 基础版；运行 `scripts/build.sh` 会在 `~/Fleasion/libfleasion/src/bin/` 里生成最终源文件。后续稳定后会把最终源码合并回 `phase2/splice_probe.rs` 并补全 LICENSE。
