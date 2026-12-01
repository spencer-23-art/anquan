package com.huating.safeinspect;

import java.net.URI;

final class PortalPolicy {
    static final String ORIGIN = "https://alphaazure.top";
    static final String HOME = ORIGIN + "/anquan/";
    static final String TASK_URL = HOME + "dashboard?task=";
    static final String TASK_EXTRA = "com.huating.safeinspect.TASK_ID";

    private PortalPolicy() {}

    static boolean isOrigin(String url) {
        if (url == null) return false;
        try {
            URI uri = URI.create(url);
            return "https".equalsIgnoreCase(uri.getScheme())
                && "alphaazure.top".equalsIgnoreCase(uri.getHost())
                && uri.getUserInfo() == null
                && (uri.getPort() == -1 || uri.getPort() == 443);
        } catch (IllegalArgumentException ignored) {
            return false;
        }
    }

    static boolean isPage(String url) {
        if (!isOrigin(url)) return false;
        String path = URI.create(url).getPath();
        if (path == null || path.indexOf('\\') >= 0) return false;
        for (String segment : path.split("/")) {
            if ("..".equals(segment) || ".".equals(segment)) return false;
        }
        return "/anquan".equals(path) || path.startsWith("/anquan/");
    }

    static long taskId(String url, String path) {
        if (!isOrigin(url)) return 0;
        URI target = URI.create(url);
        if (!path.equals(target.getRawPath()) || target.getRawQuery() == null) return 0;
        long id = 0;
        for (String part : target.getRawQuery().split("&")) {
            if (!part.startsWith("task=")) continue;
            String value = part.substring(5);
            if (id != 0 || !value.matches("[1-9][0-9]{0,15}")) return 0;
            id = Long.parseLong(value);
            if (id > 9007199254740991L) return 0;
        }
        return id;
    }
}
