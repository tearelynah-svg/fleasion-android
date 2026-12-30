package com.fleasion.android;

import android.content.Context;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Comparator;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public final class ProxyManager {
    private ProxyManager() {}

    public static final String TMP = "/data/local/tmp";
    public static final String BIN = TMP + "/splice_probe";
    public static final String CFG = TMP + "/fl_cfg.json";
    public static final String FFLAGS = TMP + "/fl_fflags.json";
    public static final String MIRROR = TMP + "/fl_mirror.json";
    private static volatile Process proxyProcess;
    private static volatile String lastTun = "";

    public static boolean isRunning() {
        Process process = proxyProcess;
        if (process == null) return false;
        try {
            process.exitValue();
            return false;
        } catch (IllegalThreadStateException running) {
            return true;
        }
    }

    public static File cfgDir(Context context) {
        File dir = new File(context.getFilesDir(), "cfgs");
        if (!dir.exists()) dir.mkdirs();
        return dir;
    }

    public static List<String> listConfigs(Context context) {
        List<String> names = new ArrayList<>();
        File[] files = cfgDir(context).listFiles();
        if (files != null) {
            Arrays.sort(files, new Comparator<File>() {
                @Override
                public int compare(File first, File second) {
                    return first.getName().compareTo(second.getName());
                }
            });
            for (File file : files) {
                if (file.isFile() && file.getName().endsWith(".json")) {
                    names.add(file.getName().substring(0, file.getName().length() - 5));
                }
            }
        }
        return names;
    }

    public static File cfgFile(Context context, String name) {
        return new File(cfgDir(context), name + ".json");
    }

    public static String readText(File file) {
        try (FileInputStream in = new FileInputStream(file)) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buffer = new byte[4096];
            int read;
            while ((read = in.read(buffer)) > 0) out.write(buffer, 0, read);
            return new String(out.toByteArray(), StandardCharsets.UTF_8);
        } catch (Exception error) {
            return null;
        }
    }

    public static boolean writeText(File file, String text) {
        try (FileOutputStream out = new FileOutputStream(file)) {
            out.write(text.getBytes(StandardCharsets.UTF_8));
            return true;
        } catch (Exception error) {
            return false;
        }
    }

    public static String robloxUid(Context context) {
        try {
            ApplicationInfo info = context.getPackageManager()
                    .getApplicationInfo("com.roblox.client", 0);
            return String.valueOf(info.uid);
        } catch (PackageManager.NameNotFoundException error) {
            return null;
        }
    }

    public static String lastTun() {
        return lastTun;
    }

    public static synchronized String start(Context context, String cfgName) {
        stopInternal(context, false);
        ProxyState.clearLog();
        ProxyState.log("[app] 正在启动 fleasion-yurt ...");
        boolean root = Shell.available();
        ProxyState.setRootOk(root);
        if (!root) {
            return "无法获取 root（su 失败）";
        }
        String uid = robloxUid(context);
        if (uid == null) {
            return "未找到 Roblox（com.roblox.client）";
        }
        String links = Shell.run("ip link");
        Matcher matcher = Pattern.compile("tun[0-9]+").matcher(links);
        if (!matcher.find()) {
            return "未检测到加速器的 tun 接口，请先打开游戏加速器（关闭 VPN）";
        }
        String tun = matcher.group();
        lastTun = tun;
        ProxyState.log("[app] 加速器接口: " + tun + " · Roblox UID: " + uid);

        try {
            File cached = new File(context.getCacheDir(), "splice_probe");
            try (InputStream in = context.getAssets().open("splice_probe");
                 OutputStream out = new FileOutputStream(cached)) {
                byte[] buffer = new byte[16384];
                int read;
                while ((read = in.read(buffer)) > 0) out.write(buffer, 0, read);
            }
            String out = Shell.run("mkdir -p " + TMP + " && cp '" + cached.getAbsolutePath()
                    + "' " + BIN + " && chmod 755 " + BIN);
            if (out.startsWith("ERROR")) return "释放代理程序失败: " + out;
        } catch (Exception error) {
            return "释放代理程序失败: " + error.getMessage();
        }

        if (cfgName == null || cfgName.isEmpty()) return "请先创建或选择一个配置";
        File cfg = cfgFile(context, cfgName);
        if (!cfg.isFile()) return "配置文件不存在: " + cfgName;
        String outCfg = Shell.run("cp '" + cfg.getAbsolutePath() + "' " + CFG
                + " && chmod 644 " + CFG);
        if (outCfg.startsWith("ERROR")) return "写入 cfg 失败: " + outCfg;

        File fflagsFile = new File(context.getFilesDir(), "fflags.json");
        if (fflagsFile.isFile()) {
            Shell.run("cp '" + fflagsFile.getAbsolutePath() + "' " + FFLAGS
                    + " && chmod 644 " + FFLAGS);
        }

        File mirrorFile = new File(context.getFilesDir(), "mirror.json");
        if (mirrorFile.isFile()) {
            Shell.run("cp '" + mirrorFile.getAbsolutePath() + "' " + MIRROR
                    + " && chmod 644 " + MIRROR);
        } else {
            Shell.run("rm -f " + MIRROR);
        }

        Shell.run("settings put global http_proxy :0");
        Shell.run("iptables -t nat -D OUTPUT -m owner --uid-owner " + uid
                + " -p tcp --dport 443 -j REDIRECT --to-ports 8899 2>/dev/null");
        Shell.run("ip rule del priority 10000 2>/dev/null");
        String ruleOut = Shell.run("ip rule add uidrange 0-0 lookup " + tun + " priority 10000");
        if (!ruleOut.isEmpty()) return "添加 ip rule 失败: " + ruleOut;
        String iptOut = Shell.run("iptables -t nat -A OUTPUT -m owner --uid-owner " + uid
                + " -p tcp --dport 443 -j REDIRECT --to-ports 8899");
        if (!iptOut.isEmpty()) {
            cleanup(uid);
            return "添加 iptables 失败: " + iptOut;
        }
        ProxyState.log("[app] ip rule 与 iptables 已设置，启动代理");

        try {
            ProcessBuilder builder = new ProcessBuilder("su", "-c", "exec " + BIN + " --transparent");
            builder.redirectErrorStream(true);
            Process process = builder.start();
            proxyProcess = process;
            final InputStream stream = process.getInputStream();
            Thread reader = new Thread(new Runnable() {
                @Override
                public void run() {
                    try {
                        byte[] buffer = new byte[4096];
                        StringBuilder partial = new StringBuilder();
                        int read;
                        while ((read = stream.read(buffer)) > 0) {
                            partial.append(new String(buffer, 0, read, StandardCharsets.UTF_8));
                            int index;
                            while ((index = partial.indexOf("\n")) >= 0) {
                                String line = partial.substring(0, index).trim();
                                partial.delete(0, index + 1);
                                if (!line.isEmpty()) ProxyState.log(line);
                            }
                        }
                        if (partial.length() > 0) ProxyState.log(partial.toString().trim());
                    } catch (Exception ignored) {
                    }
                    if (ProxyState.isRunning()) {
                        ProxyState.setRunning(false);
                        ProxyState.setStatus("代理进程已退出");
                        ProxyState.log("[app] 代理进程已退出");
                    }
                }
            });
            reader.setDaemon(true);
            reader.start();
            ProxyState.setRunning(true);
            ProxyState.setStatus("运行中 · " + tun + " · UID " + uid + " · " + cfgName);
            return null;
        } catch (Exception error) {
            cleanup(uid);
            return "启动代理失败: " + error.getMessage();
        }
    }

    public static synchronized void stop(Context context) {
        stopInternal(context, true);
    }

    private static void stopInternal(Context context, boolean updateStatus) {
        ProxyState.setRunning(false);
        Process process = proxyProcess;
        proxyProcess = null;
        Shell.run("for p in $(pidof splice_probe 2>/dev/null); do kill -9 $p; done");
        if (process != null) {
            try {
                process.destroy();
            } catch (Exception ignored) {
            }
        }
        String uid = robloxUid(context);
        cleanup(uid);
        if (updateStatus) {
            ProxyState.setStatus("已停止");
            ProxyState.log("[app] 代理已停止，路由已清理");
        }
    }

    private static void cleanup(String uid) {
        if (uid != null) {
            Shell.run("iptables -t nat -D OUTPUT -m owner --uid-owner " + uid
                    + " -p tcp --dport 443 -j REDIRECT --to-ports 8899 2>/dev/null");
        }
        Shell.run("ip rule del priority 10000 2>/dev/null");
        Shell.run("settings put global http_proxy :0");
    }
}
