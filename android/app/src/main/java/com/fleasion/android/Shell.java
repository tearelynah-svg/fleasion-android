package com.fleasion.android;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;

public final class Shell {
    private Shell() {}

    public static String run(String command) {
        try {
            Process process = new ProcessBuilder("su", "-c", command)
                    .redirectErrorStream(true)
                    .start();
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buffer = new byte[4096];
            int read;
            InputStream in = process.getInputStream();
            while ((read = in.read(buffer)) > 0) {
                out.write(buffer, 0, read);
            }
            process.waitFor();
            return new String(out.toByteArray(), StandardCharsets.UTF_8).trim();
        } catch (Exception error) {
            return "ERROR: " + error.getMessage();
        }
    }

    public static boolean available() {
        return run("id").contains("uid=0");
    }
}
