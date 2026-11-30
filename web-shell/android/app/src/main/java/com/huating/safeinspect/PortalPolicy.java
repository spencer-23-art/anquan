package com.huating.safeinspect;

import java.net.URI;

final class PortalPolicy {
    static final String ORIGIN = "https://alphaazure.top";
    static final String HOME = ORIGIN + "/anquan/";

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
}
