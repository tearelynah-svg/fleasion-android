package com.fleasion.android;

import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;

public class MainActivity extends Activity {
    private static final int REQ_FILE = 1001;
    private static final int REQ_NOTIFY = 1002;
    private WebView webView;
    private ValueCallback<Uri[]> fileCallback;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission("android.permission.POST_NOTIFICATIONS") != 0) {
            requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, REQ_NOTIFY);
        }
        webView = new WebView(this);
        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(true);
        settings.setAllowContentAccess(true);
        webView.setBackgroundColor(0xFF15181E);
        webView.addJavascriptInterface(new Bridge(), "Fleasion");
        webView.setWebViewClient(new WebViewClient());
        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback,
                                             FileChooserParams params) {
                if (fileCallback != null) fileCallback.onReceiveValue(null);
                fileCallback = callback;
                Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
                intent.addCategory(Intent.CATEGORY_OPENABLE);
                intent.setType("*/*");
                try {
                    startActivityForResult(intent, REQ_FILE);
                } catch (Exception error) {
                    fileCallback = null;
                    return false;
                }
                return true;
            }
        });
        setContentView(webView);
        webView.loadUrl("file:///android_asset/index.html");
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (requestCode == REQ_FILE) {
            if (fileCallback != null) {
                Uri[] result = null;
                if (resultCode == RESULT_OK && data != null && data.getData() != null) {
                    result = new Uri[]{data.getData()};
                }
                fileCallback.onReceiveValue(result);
                fileCallback = null;
            }
            return;
        }
        super.onActivityResult(requestCode, resultCode, data);
    }

    private class Bridge {
        private void toast(final String text) {
            MainActivity.this.runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    Toast.makeText(MainActivity.this, text, Toast.LENGTH_SHORT).show();
                }
            });
        }

        private JSONObject readFflags() {
            try {
                File file = new File(getFilesDir(), "fflags.json");
                if (!file.isFile()) {
                    JSONObject init = new JSONObject();
                    init.put("enabled", false);
                    init.put("flags", new JSONObject());
                    ProxyManager.writeText(file, init.toString());
                    return init;
                }
                String text = ProxyManager.readText(file);
                if (text == null) throw new Exception("read failed");
                return new JSONObject(text);
            } catch (Exception error) {
                try {
                    JSONObject init = new JSONObject();
                    init.put("enabled", false);
                    init.put("flags", new JSONObject());
                    return init;
                } catch (Exception ignored) {
                    return new JSONObject();
                }
            }
        }

        private JSONObject readMirror() {
            try {
                File file = new File(getFilesDir(), "mirror.json");
                if (!file.isFile()) {
                    JSONObject init = new JSONObject();
                    init.put("enabled", true);
                    init.put("prefix", "https://gh-proxy.com/");
                    ProxyManager.writeText(file, init.toString());
                    return init;
                }
                String text = ProxyManager.readText(file);
                if (text == null) throw new Exception("read failed");
                JSONObject parsed = new JSONObject(text);
                if (!parsed.has("enabled")) parsed.put("enabled", true);
                if (!parsed.has("prefix")) parsed.put("prefix", "https://gh-proxy.com/");
                return parsed;
            } catch (Exception error) {
                try {
                    JSONObject init = new JSONObject();
                    init.put("enabled", true);
                    init.put("prefix", "https://gh-proxy.com/");
                    return init;
                } catch (Exception ignored) {
                    return new JSONObject();
                }
            }
        }

        @JavascriptInterface
        public String getState() {
            try {
                JSONObject state = new JSONObject();
                state.put("running", ProxyState.isRunning() || ProxyManager.isRunning());
                state.put("status", ProxyState.getStatus());
                state.put("log", ProxyState.getLog());
                state.put("root", ProxyState.isRootOk());
                String uid = ProxyManager.robloxUid(MainActivity.this);
                state.put("robloxUid", uid == null ? "" : uid);
                state.put("tun", ProxyManager.lastTun());
                JSONArray configs = new JSONArray();
                for (String name : ProxyManager.listConfigs(MainActivity.this)) configs.put(name);
                state.put("configs", configs);
                state.put("selected", getSharedPreferences("fleasion", MODE_PRIVATE)
                        .getString("selected", ""));
                state.put("fflags", readFflags());
                state.put("mirror", readMirror());
                return state.toString();
            } catch (Exception error) {
                return "{}";
            }
        }

        @JavascriptInterface
        public String readConfig(String name) {
            if (name == null || name.isEmpty()) return "";
            String text = ProxyManager.readText(ProxyManager.cfgFile(MainActivity.this, name));
            return text == null ? "" : text;
        }

        @JavascriptInterface
        public boolean saveConfig(String name, String json) {
            if (name == null || name.trim().isEmpty()) return false;
            return ProxyManager.writeText(ProxyManager.cfgFile(MainActivity.this, name.trim()), json);
        }

        @JavascriptInterface
        public boolean deleteConfig(String name) {
            File file = ProxyManager.cfgFile(MainActivity.this, name);
            boolean ok = file.delete();
            if (name.equals(getSharedPreferences("fleasion", MODE_PRIVATE)
                    .getString("selected", ""))) {
                getSharedPreferences("fleasion", MODE_PRIVATE).edit().remove("selected").apply();
            }
            return ok;
        }

        @JavascriptInterface
        public void selectConfig(String name) {
            getSharedPreferences("fleasion", MODE_PRIVATE).edit()
                    .putString("selected", name).apply();
        }

        @JavascriptInterface
        public boolean saveFflags(String json) {
            return ProxyManager.writeText(new File(getFilesDir(), "fflags.json"), json);
        }

        @JavascriptInterface
        public boolean saveMirror(String json) {
            return ProxyManager.writeText(new File(getFilesDir(), "mirror.json"), json);
        }

        @JavascriptInterface
        public void startProxy() {
            MainActivity.this.runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    String selected = getSharedPreferences("fleasion", MODE_PRIVATE)
                            .getString("selected", "");
                    if (selected.isEmpty()) {
                        toast("请先创建或选择配置");
                        return;
                    }
                    ProxyState.clearLog();
                    ProxyState.setStatus("正在启动…");
                    Intent intent = new Intent(MainActivity.this, ProxyService.class);
                    intent.setAction(ProxyService.ACTION_START);
                    intent.putExtra(ProxyService.EXTRA_CFG, selected);
                    startForegroundService(intent);
                }
            });
        }

        @JavascriptInterface
        public void stopProxy() {
            MainActivity.this.runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    ProxyState.setStatus("正在停止…");
                    Intent intent = new Intent(MainActivity.this, ProxyService.class);
                    intent.setAction(ProxyService.ACTION_STOP);
                    startService(intent);
                }
            });
        }

        @JavascriptInterface
        public void clearLog() {
            ProxyState.clearLog();
        }

        @JavascriptInterface
        public void copyText(final String text) {
            MainActivity.this.runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    ClipboardManager manager = (ClipboardManager)
                            getSystemService(Context.CLIPBOARD_SERVICE);
                    manager.setPrimaryClip(ClipData.newPlainText("fleasion", text));
                    toast("已复制到剪贴板");
                }
            });
        }
    }
}
