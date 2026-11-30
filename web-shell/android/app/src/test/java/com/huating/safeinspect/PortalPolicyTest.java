package com.huating.safeinspect;

import org.junit.Test;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

public final class PortalPolicyTest {
    @Test
    public void acceptsPortalAndDeepLinks() {
        assertTrue(PortalPolicy.isPage(PortalPolicy.HOME));
        assertTrue(PortalPolicy.isPage("https://alphaazure.top:443/anquan/dashboard?task=123"));
    }

    @Test
    public void rejectsUrlsOutsidePortalBoundary() {
        assertFalse(PortalPolicy.isPage("http://alphaazure.top/anquan/"));
        assertFalse(PortalPolicy.isPage("https://alphaazure.top.example.org/anquan/"));
        assertFalse(PortalPolicy.isPage("https://alphaazure.top:8043/anquan/"));
        assertFalse(PortalPolicy.isPage("https://other@alphaazure.top/anquan/"));
        assertFalse(PortalPolicy.isPage("https://alphaazure.top/anquanx/"));
        assertFalse(PortalPolicy.isPage("https://alphaazure.top/anquan/%2e%2e/other"));
        assertFalse(PortalPolicy.isPage("https://alphaazure.top/anquan/%5cother"));
    }
}
