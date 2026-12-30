package com.fleasion.android;

public final class ProxyState {
    private ProxyState() {}

    private static final StringBuilder LOG = new StringBuilder();
    private static final int MAX_LOG = 80000;
    private static volatile boolean running = false;
    private static volatile boolean rootOk = false;
    private static volatile String status = "未启动";

    public static synchronized void log(String line) {
        if (LOG.length() > MAX_LOG) {
            LOG.delete(0, LOG.length() - MAX_LOG);
        }
        LOG.append(line).append('\n');
    }

    public static synchronized String getLog() {
        return LOG.toString();
    }

    public static synchronized void clearLog() {
        LOG.setLength(0);
    }

    public static boolean isRunning() {
        return running;
    }

    public static void setRunning(boolean value) {
        running = value;
    }

    public static boolean isRootOk() {
        return rootOk;
    }

    public static void setRootOk(boolean value) {
        rootOk = value;
    }

    public static String getStatus() {
        return status;
    }

    public static void setStatus(String value) {
        status = value;
    }
}
