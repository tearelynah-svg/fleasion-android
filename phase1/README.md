# Phase 1：在 root 的 Android 手机上验证 TLS 密钥扫描

前提：手机已 root（Magisk / KernelSU / SukiSU 等），已安装 Termux（从 F-Droid 或 GitHub Releases 安装，不要用 Play 商店旧版），并且已安装、登录 Roblox（包名 `com.roblox.client`）。

## 1. Termux 里安装工具

```bash
pkg update -y && pkg install -y python rust clang git tsu
```

## 2. 克隆源码

```bash
cd ~
git clone --depth 1 https://github.com/fleasion/Fleasion.git
git clone --depth 1 https://github.com/tearelynah-svg/fleasion-android.git
```

如果 GitHub 访问慢，可以在 Termux 里先配置代理/加速。

## 3. 打 Android 编译补丁并放入探测程序

```bash
python3 ~/fleasion-android/phase1/patch_android.py ~/Fleasion
```

## 4. 编译（第一次会下载 Rust crates，需要几分钟）

```bash
cd ~/Fleasion/libfleasion
cargo build --release --bin scan_android
```

## 5. 用 root 运行

先打开 Roblox，停留在主界面/商店/进入任意游戏，然后回到 Termux：

```bash
cp ~/Fleasion/libfleasion/target/release/scan_android /data/local/tmp/scan_android
chmod 755 /data/local/tmp/scan_android
su -c /data/local/tmp/scan_android
```

如果提示授权请点允许（KernelSU/SukiSU 会弹窗）。也可以用：

```bash
tsu -c /data/local/tmp/scan_android
```

## 6. 期望输出

```
pid=12345 maps=... regions=... bytes=...MiB module=Some(...)
found N TLS connections in X.XXs
  conn 1 client_random=...
```

- `found N` > 0：Phase 1 成功，说明 Roblox Android 的 OpenSSL TLS 1.3 会话密钥可以被扫描出来，可进入 Phase 2。
- `found 0` 或报错：把完整输出（包括 `pid=...` 那行和任何报错）发回来，需要针对真机 Roblox 调整扫描区域/特征。

## 其它检查（可选）

```bash
su -c "which iptables nft; iptables -t nat -L -n 2>&1 | head -5"
dumpsys package com.roblox.client | grep -m1 versionName
```
