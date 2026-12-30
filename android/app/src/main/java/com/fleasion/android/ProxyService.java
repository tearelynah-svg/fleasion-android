package com.fleasion.android;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.IBinder;

public class ProxyService extends Service {
    public static final String ACTION_START = "com.fleasion.android.START";
    public static final String ACTION_STOP = "com.fleasion.android.STOP";
    public static final String EXTRA_CFG = "cfg";
    private static final String CHANNEL = "fleasion_proxy";
    private static final int NOTIFY_ID = 1;

    @Override
    public void onCreate() {
        super.onCreate();
        NotificationManager manager = getSystemService(NotificationManager.class);
        if (Build.VERSION.SDK_INT >= 26) {
            NotificationChannel channel = new NotificationChannel(CHANNEL, "fleasion-yurt 代理", NotificationManager.IMPORTANCE_LOW);
            manager.createNotificationChannel(channel);
        }
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        String action = intent == null ? null : intent.getAction();
        if (ACTION_STOP.equals(action)) {
            new Thread(new Runnable() {
                @Override
                public void run() {
                    ProxyManager.stop(ProxyService.this);
                    stopForegroundCompat();
                    stopSelf();
                }
            }).start();
            return START_NOT_STICKY;
        }
        if (ACTION_START.equals(action)) {
            final String cfg = intent.getStringExtra(EXTRA_CFG);
            startForegroundCompat("正在启动代理…");
            new Thread(new Runnable() {
                @Override
                public void run() {
                    String error = ProxyManager.start(ProxyService.this, cfg);
                    if (error != null) {
                        ProxyState.log("[app] " + error);
                        ProxyState.setStatus(error);
                        stopForegroundCompat();
                        stopSelf();
                    } else {
                        updateNotification("代理运行中");
                    }
                }
            }).start();
        }
        return START_NOT_STICKY;
    }

    private Notification buildNotification(String text) {
        Notification.Builder builder = new Notification.Builder(this, CHANNEL);
        builder.setContentTitle("fleasion-yurt")
                .setContentText(text)
                .setSmallIcon(android.R.drawable.ic_dialog_info)
                .setOngoing(true);
        return builder.build();
    }

    private void startForegroundCompat(String text) {
        Notification notification = buildNotification(text);
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(NOTIFY_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
        } else {
            startForeground(NOTIFY_ID, notification);
        }
    }

    private void updateNotification(String text) {
        NotificationManager manager = getSystemService(NotificationManager.class);
        manager.notify(NOTIFY_ID, buildNotification(text));
    }

    private void stopForegroundCompat() {
        stopForeground(STOP_FOREGROUND_REMOVE);
    }

    @Override
    public void onDestroy() {
        if (ProxyState.isRunning()) {
            ProxyManager.stop(this);
        }
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
