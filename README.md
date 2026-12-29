# Fleasion Android（非官方 root 移植，开发中）

在 root 的 Android 手机上复刻 [Fleasion](https://github.com/fleasion/Fleasion) 的 Roblox 实时资产替换能力。

> 非 Fleasion 官方项目。本仓库基于/依赖 fleasion/Fleasion（GPL-3.0），按 GPL-3.0 发布，详见 `NOTICE.md`；完整协议文本以上游仓库的 `LICENSE` 为准（发布前会补全到本仓库 `LICENSE`）。
> Roblox 不允许本地资产替换；使用风险自负，可能被封号。建议小号测试。

## 当前进度

- **Phase 1（已完成）**：在 Redmi K80（Android 17 / SukiSU）上用 `libfleasion` keyscan 扫描 `com.roblox.client`，真机 Roblox 进程 0.10s 扫到 8 条 TLS 1.3 连接密钥。
- **Phase 2（进行中）**：本地显式 CONNECT 代理 + TLS splice；Roblox 走 Android 系统 HTTP 代理（已验证 `CONNECT host:443`），无需 iptables。
- Phase 3：assetdelivery 响应改写（资产 ID 互换/重定向/本地文件替换，复用 Fleasion 的格式转换）。
- Phase 4：Android 端 UI / 规则管理 / 打包。

## 目录

- `phase1/patch_android.py`：给 Fleasion 源码打 Android 编译补丁
- `phase1/scan_android.rs`：密钥扫描探测程序（会被复制到 `libfleasion/src/bin/`）
- `phase1/README.md`：Phase 1 Termux 编译与运行步骤
- `phase2/splice_probe.rs`：Phase 2a 被动 TLS splice 解密探测代理
- `phase2/README.md`：Phase 2a 运行步骤

## 目标设备

- Redmi K80（arm64），PixelOS Android 17
- SukiSU（KernelSU）root
- Termux（F-Droid / GitHub 版）
