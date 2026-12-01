package com.huating.safeinspect;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.os.Build;
import android.os.Bundle;
import android.text.InputType;
import android.view.View;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.Toast;

import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;

import com.enterprise.push.EnterprisePush;
import com.enterprise.push.PushSettings;
import com.enterprise.push.WebPushBridge;

import java.net.URI;

public final class EnterprisePushActivity extends Activity {
    private static final String PATH = "/enterprise-push/";
    private static final String HOME = PortalPolicy.ORIGIN + PATH;
    private static final int PERMISSION = 231;
    private WebView web;
    private WebPushBridge bridge;
    private String pendingKey;

    private static boolean accepts(String url) {
        return PortalPolicy.isOrigin(url) && PATH.equals(URI.create(url).getRawPath());
    }

    @Override
    protected void onCreate(Bundle savedState) {
        super.onCreate(savedState);
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        ViewCompat.setOnApplyWindowInsetsListener(root, (view, insets) -> {
            var bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout());
            var keyboard = insets.getInsets(WindowInsetsCompat.Type.ime());
            view.setPadding(bars.left, bars.top, bars.right, Math.max(bars.bottom, keyboard.bottom));
            return WindowInsetsCompat.CONSUMED;
        });
        Button settings = new Button(this);
        settings.setText("通知设备设置");
        settings.setOnClickListener(ignored -> configure());
        root.addView(settings);

        web = new WebView(this);
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setAllowFileAccess(false);
        web.getSettings().setAllowContentAccess(false);
        web.getSettings().setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, false);
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                String url = request.getUrl().toString();
                if (request.isForMainFrame() && request.hasGesture()) {
                    long task = PortalPolicy.taskId(url, "/anquan/dashboard");
                    if (task != 0) {
                        openTask(task);
                        return true;
                    }
                }
                return !request.isForMainFrame() || !accepts(url);
            }
        });
        root.addView(web, new LinearLayout.LayoutParams(-1, 0, 1));
        setContentView(root);
        try {
            bridge = new WebPushBridge(web, PortalPolicy.ORIGIN);
            openNotification(getIntent());
        } catch (IllegalStateException unsupported) {
            show("请更新 Android System WebView 后再使用企业通知");
            settings.setEnabled(false);
        }
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        if (bridge != null) openNotification(intent);
    }

    private void openNotification(Intent intent) {
        String destination = EnterprisePush.INSTANCE.handleNotification(this, intent);
        long task = PortalPolicy.taskId(destination, PATH);
        if (task != 0) {
            openTask(task);
            return;
        }
        web.loadUrl(accepts(destination) ? destination : HOME);
    }

    private void openTask(long task) {
        startActivity(new Intent(this, MainActivity.class)
            .putExtra(PortalPolicy.TASK_EXTRA, task)
            .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP));
        finish();
    }

    private void configure() {
        EditText field = new EditText(this);
        field.setHint("Android 设备密钥");
        field.setSingleLine();
        field.setSaveEnabled(false);
        field.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);
        field.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        AlertDialog dialog = new AlertDialog.Builder(this).setTitle("企业通知")
            .setView(field)
            .setPositiveButton("绑定并开启", null)
            .setNegativeButton("恢复连接", (ignored, button) -> authorise(null))
            .setNeutralButton("解除本机绑定", (ignored, button) -> {
                EnterprisePush.INSTANCE.clearDevice(this);
                web.reload();
            }).create();
        dialog.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        dialog.show();
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(ignored -> {
            String key = field.getText().toString().trim();
            if (!key.matches("[A-Za-z0-9_-]{43}")) {
                field.setError("设备密钥格式不正确");
                return;
            }
            field.getText().clear();
            dialog.dismiss();
            authorise(key);
        });
    }

    private void authorise(String key) {
        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != android.content.pm.PackageManager.PERMISSION_GRANTED) {
            pendingKey = key;
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, PERMISSION);
        } else {
            startPush(key);
        }
    }

    @Override
    public void onRequestPermissionsResult(int request, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(request, permissions, results);
        if (request != PERMISSION) return;
        String key = pendingKey;
        pendingKey = null;
        if (EnterprisePush.INSTANCE.hasNotificationPermission(this)) startPush(key);
        else show("尚未开启系统通知");
    }

    private void startPush(String key) {
        if (!EnterprisePush.INSTANCE.hasNotificationPermission(this)) {
            show("请在系统设置中开启通知");
            return;
        }
        try {
            if (key == null) {
                if (!EnterprisePush.INSTANCE.resume(this)) {
                    show("请先绑定 Android 设备");
                    return;
                }
            } else {
                EnterprisePush.INSTANCE.start(this, new PushSettings(
                    PortalPolicy.ORIGIN, key, R.drawable.ic_enterprise_notification, EnterprisePushActivity.class, false));
            }
            web.reload();
            show("已请求建立推送连接");
        } catch (RuntimeException failure) {
            show("无法启动推送，请从应用前台重试");
        }
    }

    private void show(String text) {
        Toast.makeText(this, text, Toast.LENGTH_LONG).show();
    }

    @Override
    protected void onDestroy() {
        pendingKey = null;
        if (bridge != null) bridge.close();
        if (web != null) web.destroy();
        super.onDestroy();
    }
}
