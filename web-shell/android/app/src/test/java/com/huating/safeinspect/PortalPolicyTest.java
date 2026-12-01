package com.huating.safeinspect;

import org.junit.Test;

import static org.junit.Assert.assertEquals;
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

    @Test
    public void notificationTaskIdRequiresTrustedRouteAndOneValidId() {
        String path = "/enterprise-push/";
        String home = PortalPolicy.ORIGIN + path;
        assertEquals(42, PortalPolicy.taskId(home + "?task=42", path));
        assertEquals(0, PortalPolicy.taskId(home + "?task=42&task=7", path));
        assertEquals(0, PortalPolicy.taskId(home + "?task=%34%32", path));
        assertEquals(0, PortalPolicy.taskId(home + "?task=9007199254740992", path));
        assertEquals(0, PortalPolicy.taskId("https://example.org" + path + "?task=42", path));
        assertEquals(0, PortalPolicy.taskId(PortalPolicy.TASK_URL + "42", path));
        assertEquals(42, PortalPolicy.taskId(PortalPolicy.TASK_URL + "42", "/anquan/dashboard"));
    }
}
