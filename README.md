# Fleasion Android（非官方 root 移植）

[English](README.en.md) | **中文**

在 root 的 Android 手机上复刻 [Fleasion](https://github.com/fleasion/Fleasion) 的 Roblox 资产替换能力：本地 TLS 1.3 splice 代理拦截 Roblox 的 HTTPS 资产请求并改写，客户端照常走游戏加速器（不占用 VPN 槽）。

> 非 Fleasion 官方项目。本仓库基于并链接 fleasion/Fleasion（GPL-3.0），按 GPL-3.0 发布，完整许可证见 `LICENSE`，声明见 `NOTICE.md`。
> Roblox 不允许本地资产替换；使用风险自负，可能被封号。建议小号测试。

## 效果截图

![AK-47 贴图替换效果](docs/screenshots/ak47-skin.jpg)

![刀模型替换效果](docs/screenshots/knife-model.jpg)

## 已验证能力

测试设备：Redmi K80（arm64），PixelOS Android 17，SukiSU（KernelSU）root，Termux；Roblox 包名 `com.roblox.client`。

- **透明 TLS splice**：`iptables` 只重定向 Roblox UID 的 TCP 443 到本地 8899；`ip rule ... uidrange 0-0 lookup tunX priority 10000` 让代理上游也走游戏加速器，因此加速器和代理可同时工作。
- **官方 Fleasion cfg 输入**：读取 `/data/local/tmp/fl_cfg.json` 的 `replacement_rules`（含 `type:"group"` + `children` 递归分组、`enabled:false` 跳过、`mode`、`with_id`、`cdn_url`、`local_path`）。
- **`mode:"id"` ID 互换**：改写 `/v1|v2|v3/assets/batch` 中的 `assetId` 以及 `/v1|v2/asset?id=`、`/v1|v2/assetId/<id>` 直接接口。真机验证过：默认 R15 动作包 → Zombie Animation Pack、Kontra 的音效/枪械/刀图标互换、T 刀 → bayonet。
- **移除规则**：`mode:"id"` 且 `with_id` 缺失或为 `null`，或 `mode:"remove"`，按官方 Fleasion 语义视为移除该资产。batch 请求中删除条目，并在服务器响应里注入 not-found 错误（v1/v2 与 v3 各自格式）。真机验证过 Kontra 的袖子、arms、狙击圈、skybox。
- **prewarm 禁用**：把 `/v3/assets/prewarm` 改写为 `/v3/assets/prewarm-disabled`，强制资产走 batch 查询，规则才有机会命中。
- **`mode:"cdn"` 外链替换**：把 batch 响应对应资产的 `location` / `locations[*].location` 改写为 cfg 中的 `cdn_url`。注意：测试环境下手机开加速器时无法同时开 VPN，GitHub raw 链接往往不可达，因此依赖 GitHub 的 CDN 规则在真机上不一定能下载；能直连的外链可以生效。
- **`mode:"local"` 本地文件替换**：把 batch 响应对应资产的下载地址改为代理专用地址 `https://<原CDN主机>/__fleasion__/asset/<资产ID>`，Roblox 请求该地址时由代理读取 `local_path` 本地文件返回（支持 GET/HEAD，按内容识别 PNG/JPEG/WebP/GIF）。已通过编译检查，尚未在真机验证；该功能要求 CDN 连接为 HTTP/1.1。
- **旧规则文件兼容**：仍支持 `/data/local/tmp/fl_rules.txt`，每行 `OLD:NEW`（也支持空格 / `->`、`#` 注释）。cfg 与旧规则文件同时存在时优先使用 cfg。

## 构建（Termux）

```bash
cd ~
git clone --depth 1 https://github.com/fleasion/Fleasion.git
git clone --depth 1 https://github.com/tearelynah-svg/fleasion-android.git
bash ~/fleasion-android/scripts/build.sh
```

`scripts/build.sh` 依次执行：给 Fleasion 打 Android 编译补丁 → 生成透明模式源码 → 生成 Phase 3 改写源码 → `cargo build --release --bin splice_probe` → 复制到 `/data/local/tmp/splice_probe`。

依赖：Termux 的 `python rust clang git tsu`；首次编译需要联网下载 crates。修改 cfg 不需要重新编译。

## 使用

前提：root；**加速器开启、VPN 关闭**；Roblox 从后台彻底划掉后重开。

### 1. 写入配置

代理启动时默认按顺序查找：

1. `/data/local/tmp/fl_cfg.json`（官方 Fleasion cfg 格式，推荐）
2. `/data/local/tmp/fl_rules.txt`（旧格式，每行 `OLD:NEW`）

也可以用 `--cfg PATH` / `--rules PATH` 显式指定。

最小 cfg 示例（ID 互换）：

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

复制到手机并启动代理：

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

更多示例见 `examples/`。

### 2. 启动 / 停止

```bash
bash ~/fleasion-android/scripts/start.sh
```

`start.sh` 会清系统 HTTP 代理、查找 Roblox UID、自动检测 `tunX`（避开系统内置 `tunl0`）、添加 `ip rule priority 10000` 与 iptables REDIRECT，然后运行 `/data/local/tmp/splice_probe --transparent`。

启动日志示例（Kontra cfg）：

```
[cfg] /data/local/tmp/fl_cfg.json: 10 replacement rule(s), 5 removal rule(s), 3 disabled, 6 cdn rule(s), 0 local rule(s), 0 unsupported
[rules] 23 replacement(s), 4 removal(s), 6 cdn rule(s), 0 local rule(s), auto_swap=false
[splice] listening 127.0.0.1:8899 mode=transparent ...
```

测完在 Termux 按 `Ctrl+C`，再清理路由和 iptables：

```bash
bash ~/fleasion-android/scripts/stop.sh
```

### 3. 常用日志

| 日志 | 含义 |
| --- | --- |
| `[batch] assetdelivery.roblox.com entries=N ids=[...]` | 抓到 batch 请求（只打印前 12 个 ID） |
| `[replace] assetdelivery.roblox.com batch /v3/assets/batch: N asset id(s) rewritten` | ID 互换命中 |
| `[replace] assetdelivery.roblox.com direct ...` 或 `[remove] ... direct ...` | 直接资产接口命中互换 / 移除近似 |
| `[remove] ... batch ...: N asset id(s) dropped [...]` | 移除规则从 batch 请求中删掉条目 |
| `[remove] ... batch response: injected N not-found error(s) (v3=true)` | 在 batch 响应中注入 not-found |
| `[remove] ... batch request had every entry removed; answered locally ...` | 整批都被移除，本地构造响应 |
| `[cdn/local] ... batch response: rewrote N asset download location(s)` | batch 响应中的下载地址被改写（cdn/local） |
| `[local] fts.rbxcdn.com served asset <id> from <path> (<n> bytes)` | local 规则返回本地文件 |
| `[prewarm] /v3/assets/prewarm -> disabled (force batch lookups)` | prewarm 已被禁用 |

### 4. 命令行参数

- `--transparent`：透明模式（start.sh 使用）
- `--cfg PATH`：指定官方 Fleasion cfg
- `--rules PATH`：指定旧格式规则文件
- `--replace OLD:NEW`：命令行追加 ID 互换（可重复）
- `--remove OLD`：命令行追加移除 ID（可重复）
- `--auto-swap`：测试用，自动互换同 batch 里 JSON 形状相同的两个资产（正式使用不建议）
- `--hosts host1,host2` / `--port 8899` / `--out DIR`：自定义目标主机、端口、抓包输出目录

## 官方 Fleasion cfg 支持范围

| 规则形式 | 行为 |
| --- | --- |
| `mode: "id"` + 数字 `with_id` | ID 互换（`with_id` 必须 > 80） |
| `mode: "id"` 且 `with_id` 缺失/null | 移除资产 |
| `mode: "remove"` 或旧版 `"remove": true` | 移除资产 |
| `mode: "cdn"` + `cdn_url` | batch 响应的下载地址改写为外链 |
| `mode: "cdn"` 但 `cdn_url` 为空 | 按 Fleasion 语义视为移除 |
| `mode: "local"` + `local_path` | 代理读取本地文件返回 |
| `mode: "local"` 但 `local_path` 为空 | 按 Fleasion 语义视为移除 |
| `enabled: false` | 跳过 |
| `type: "group"` + `children` | 递归展开 |

- `replace_ids` 目前只接受**数字资产 ID**（> 80，兼容数字字符串）。类型名（如 `"Image"`、`"R15Animation"`）、类型 ID、`TexturePack` 槽位、`type:id` 键、`filters` 等高级规则暂时不支持，会计入日志的 `unsupported`。
- 同一条资产 ID 被多条规则命中时，**后面的规则覆盖前面的**（与 Fleasion 一致）。
- `local_path` 解析：绝对路径优先；形如 `/m9.obj` 或相对路径会先在 `/data/local/tmp/` 下查找。
- 日志中 `[cfg]` 的规则条数与 `[rules]` 的资产 ID 数可能不同：一条规则可包含多个 `replace_ids`，group 只做组织。

## 已知限制

- 主动改写只处理 **HTTP/1.1**；HTTP/2 连接（如 `apis.roblox.com` 的部分连接）会原样透传。`assetdelivery.roblox.com` 实测为 HTTP/1.1；CDN 连接若为 HTTP/2，`mode:"local"` 不会生效。
- `mode:"cdn"` / `mode:"local"` 目前只在 batch 路径生效；直接资产接口 `/v1|v2/asset` 的 cdn/local 暂不支持。
- 直接资产接口的移除采用“改写成不存在的资产 ID，让上游返回 404”的近似；batch 路径是真正的丢弃请求条目 + 响应注入。
- 依赖 GitHub raw 的 cdn 规则在“加速器开、VPN 关”的手机网络下可能下载失败（需要游戏时能直连 GitHub）。
- 规则在代理启动时读取一次，修改 cfg 后重启代理即可，无需重新编译。
- Roblox 客户端缓存可能保留旧映射；更换规则后建议重启 Roblox（必要时清缓存）。
- 需要 root；本项目仅供学习/研究，请遵守 Roblox 服务条款。

## 目录

- `phase1/scan_android.rs`、`phase1/patch_android.py`：密钥扫描探测 + Android 编译补丁
- `phase2/splice_probe.rs`、`phase2/upgrade_transparent.py`：透明 TLS splice 代理基础版
- `phase3/upgrade_phase3.py` + `phase3/phase3_block.rs.gz.b64`：资产改写、移除、cdn、local 与 cfg 解析（压缩源码块，构建脚本解压并插入）
- `phase3/README.md`、`phase3/rules.example.txt`：Phase 3 说明与旧格式规则示例
- `examples/`：官方 cfg 示例（ID 互换、移除、cdn、local）
- `docs/screenshots/`：真机替换效果截图
- `README.en.md`：English README
- `scripts/build.sh`：Termux 一键构建并复制到 `/data/local/tmp/splice_probe`
- `scripts/start.sh` / `stop.sh`：启动/清理路由与代理
- `scripts/diag.sh`：抓包与缓存诊断
- `scripts/fleasion_cfg_to_rules.py`：把官方 cfg 转成旧格式 `OLD:NEW` 的辅助脚本（不再必需，代理已原生读取 cfg）

## 开发流程

最终源码由补丁链生成（`phase2/splice_probe.rs` → `upgrade_transparent.py` → `upgrade_phase3.py`），`scripts/build.sh` 会重新生成到 `~/Fleasion/libfleasion/src/bin/splice_probe.rs`；GitHub 上的 `phase2/splice_probe.rs` 仍是 Phase 2 基础版。稳定运行后可以把生成结果合并回源码文件。

## 许可与致谢

- 本项目为 [fleasion/Fleasion](https://github.com/fleasion/Fleasion) 的非官方 Android 移植实验，与 Fleasion 项目无关。
- Fleasion 以 GNU GPL v3.0 发布；本仓库的补丁与链接代码同样按 GPL-3.0 发布，完整文本见 `LICENSE`。
- Roblox 是 Roblox Corporation 的商标；本项目与 Roblox 无关。
