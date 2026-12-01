package com.huating.safeinspect;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.PowerManager;
import android.provider.MediaStore;
import android.view.Display;
import android.view.View;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.webkit.GeolocationPermissions;
import android.webkit.PermissionRequest;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.Toast;
import android.window.OnBackInvokedDispatcher;

import androidx.core.content.FileProvider;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;

import java.io.File;
import java.io.IOException;
import java.util.Arrays;

public final class MainActivity extends Activity {
    private static final int CAMERA_PERMISSION = 100;
    private static final int LOCATION_PERMISSION = 101;
    private static final int FILE_RESULT = 102;

    private WebView web;
    private AlertDialog retryDialog;
    private ValueCallback<Uri[]> fileCallback;
    private WebChromeClient.FileChooserParams fileParams;
    private Uri capturedPhoto;
    private File capturedFile;
    private PermissionRequest videoRequest;
    private GeolocationPermissions.Callback locationCallback;
    private String locationOrigin;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        FrameLayout frame = new FrameLayout(this);
        frame.setBackgroundColor(0xffffffff);
        ViewCompat.setOnApplyWindowInsetsListener(frame, (view, windowInsets) -> {
            Insets bars = windowInsets.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout());
            Insets ime = windowInsets.getInsets(WindowInsetsCompat.Type.ime());
            view.setPadding(bars.left, bars.top, bars.right, Math.max(bars.bottom, ime.bottom));
            return WindowInsetsCompat.CONSUMED;
        });
        web = new WebView(this);
        frame.addView(web, new FrameLayout.LayoutParams(-1, -1));
        setContentView(frame);
        WindowCompat.getInsetsController(getWindow(), frame).setAppearanceLightNavigationBars(true);

        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setCacheMode(WebSettings.LOAD_DEFAULT);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, false);
        web.setWebViewClient(new PortalClient());
        web.setWebChromeClient(new PortalChrome());
        new PortalDownloads(this, web).install();

        if (Build.VERSION.SDK_INT >= 33) {
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::navigateBack);
        }
        if (!openRequestedTask(getIntent())) web.loadUrl(PortalPolicy.HOME);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        openRequestedTask(intent);
    }

    private boolean openRequestedTask(Intent intent) {
        long taskId = intent == null ? 0 : intent.getLongExtra(PortalPolicy.TASK_EXTRA, 0);
        if (taskId < 1 || taskId > 9007199254740991L) return false;
        web.loadUrl(PortalPolicy.TASK_URL + taskId);
        return true;
    }

    @Override
    protected void onResume() {
        super.onResume();
        preferSmoothDisplay();
    }

    @Override
    public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        if (focused) preferSmoothDisplay();
    }

    private void preferSmoothDisplay() {
        if (web == null) return;
        Display display = Build.VERSION.SDK_INT >= 30 ? getDisplay() : getWindowManager().getDefaultDisplay();
        if (display == null) return;
        Display.Mode current = display.getMode();
        float fast = 0f;
        for (Display.Mode mode : display.getSupportedModes()) {
            if (mode.getPhysicalWidth() == current.getPhysicalWidth() && mode.getPhysicalHeight() == current.getPhysicalHeight()) {
                fast = Math.max(fast, mode.getRefreshRate());
            }
        }
        PowerManager power = getSystemService(PowerManager.class);
        boolean smooth = fast > 60.5f && (power == null || !power.isPowerSaveMode());
        if (Build.VERSION.SDK_INT >= 35) {
            web.setRequestedFrameRate(smooth ? View.REQUESTED_FRAME_RATE_CATEGORY_HIGH : View.REQUESTED_FRAME_RATE_CATEGORY_DEFAULT);
        } else {
            WindowManager.LayoutParams attributes = getWindow().getAttributes();
            attributes.preferredRefreshRate = smooth ? fast : 0f;
            getWindow().setAttributes(attributes);
        }
    }

    void openInBrowser(Uri uri) {
        if (!"https".equalsIgnoreCase(uri.getScheme())) return;
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, uri).addCategory(Intent.CATEGORY_BROWSABLE));
        } catch (ActivityNotFoundException ignored) {
            Toast.makeText(this, R.string.open_link_failed, Toast.LENGTH_SHORT).show();
        }
    }

    private void showRetry(String failedUrl) {
        if (isFinishing() || (retryDialog != null && retryDialog.isShowing())) return;
        retryDialog = new AlertDialog.Builder(this).setMessage(R.string.connection_failed)
            .setPositiveButton(R.string.retry, (dialog, which) -> web.loadUrl(PortalPolicy.isPage(failedUrl) ? failedUrl : PortalPolicy.HOME))
            .setNegativeButton(R.string.close, null).show();
    }

    private boolean hasPermission(String name) {
        return checkSelfPermission(name) == PackageManager.PERMISSION_GRANTED;
    }

    private boolean hasLocation() {
        return hasPermission(Manifest.permission.ACCESS_COARSE_LOCATION) || hasPermission(Manifest.permission.ACCESS_FINE_LOCATION);
    }

    private boolean wantsCamera(WebChromeClient.FileChooserParams params) {
        return params != null && params.isCaptureEnabled()
            && Arrays.stream(params.getAcceptTypes()).anyMatch(type -> type.startsWith("image/"));
    }

    private void launchChooser(boolean permitCameraCapture) {
        if (fileParams == null) return;
        capturedPhoto = null;
        capturedFile = null;
        if (permitCameraCapture && wantsCamera(fileParams)) {
            try {
                File directory = new File(getCacheDir(), "capture");
                if (!directory.isDirectory() && !directory.mkdirs()) throw new IOException("Camera cache unavailable");
                capturedFile = File.createTempFile("site-", ".jpg", directory);
                capturedPhoto = FileProvider.getUriForFile(this, getPackageName() + ".files", capturedFile);
                Intent camera = new Intent(MediaStore.ACTION_IMAGE_CAPTURE).putExtra(MediaStore.EXTRA_OUTPUT, capturedPhoto);
                camera.setClipData(ClipData.newRawUri("photo", capturedPhoto));
                camera.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
                startActivityForResult(camera, FILE_RESULT);
                return;
            } catch (IOException | ActivityNotFoundException | SecurityException ignored) {
                if (capturedFile != null) capturedFile.delete();
                capturedFile = null;
                capturedPhoto = null;
            }
        }
        try {
            startActivityForResult(Intent.createChooser(fileParams.createIntent(), getString(R.string.select_file)), FILE_RESULT);
        } catch (ActivityNotFoundException ignored) {
            finishChooser(null);
        }
    }

    private void finishChooser(Uri[] urls) {
        ValueCallback<Uri[]> callback = fileCallback;
        fileCallback = null;
        fileParams = null;
        capturedPhoto = null;
        if (urls == null && capturedFile != null) capturedFile.delete();
        capturedFile = null;
        if (callback != null) callback.onReceiveValue(urls);
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request != FILE_RESULT) return;
        Uri[] urls = result == RESULT_OK && capturedPhoto != null && capturedFile != null && capturedFile.length() > 0
            ? new Uri[] { capturedPhoto } : WebChromeClient.FileChooserParams.parseResult(result, data);
        if (urls != null) urls = Arrays.stream(urls).filter(uri -> "content".equals(uri.getScheme())).toArray(Uri[]::new);
        finishChooser(urls == null || urls.length == 0 ? null : urls);
    }

    @Override
    public void onRequestPermissionsResult(int request, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(request, permissions, results);
        if (request == CAMERA_PERMISSION) {
            boolean granted = hasPermission(Manifest.permission.CAMERA);
            if (videoRequest != null) {
                if (granted && PortalPolicy.isPage(web.getUrl())) videoRequest.grant(new String[] { PermissionRequest.RESOURCE_VIDEO_CAPTURE });
                else videoRequest.deny();
                videoRequest = null;
            }
            launchChooser(granted);
        } else if (request == LOCATION_PERMISSION && locationCallback != null) {
            locationCallback.invoke(locationOrigin, hasLocation() && PortalPolicy.isPage(web.getUrl()), false);
            locationCallback = null;
        }
    }

    private void navigateBack() {
        if (web == null || !web.canGoBack()) finish();
        else web.goBack();
    }

    @Override
    public void onBackPressed() {
        navigateBack();
    }

    @Override
    protected void onDestroy() {
        finishChooser(null);
        if (retryDialog != null) retryDialog.dismiss();
        if (web != null) web.destroy();
        super.onDestroy();
    }

    private final class PortalClient extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            if (!request.isForMainFrame() || PortalPolicy.isPage(request.getUrl().toString())) return false;
            openInBrowser(request.getUrl());
            return true;
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
            if (request.isForMainFrame()) showRetry(request.getUrl().toString());
        }

        @Override
        public void onReceivedHttpError(WebView view, WebResourceRequest request, WebResourceResponse response) {
            if (request.isForMainFrame() && response.getStatusCode() >= 500) showRetry(request.getUrl().toString());
        }
    }

    private final class PortalChrome extends WebChromeClient {
        @Override
        public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
            if (!PortalPolicy.isPage(view.getUrl())) return false;
            finishChooser(null);
            fileCallback = callback;
            fileParams = params;
            if (wantsCamera(params) && !hasPermission(Manifest.permission.CAMERA)) {
                requestPermissions(new String[] { Manifest.permission.CAMERA }, CAMERA_PERMISSION);
            } else launchChooser(true);
            return true;
        }

        @Override
        public void onPermissionRequest(PermissionRequest request) {
            if (!PortalPolicy.isOrigin(request.getOrigin().toString()) || !PortalPolicy.isPage(web.getUrl())
                || !Arrays.asList(request.getResources()).contains(PermissionRequest.RESOURCE_VIDEO_CAPTURE)) {
                request.deny();
            } else if (hasPermission(Manifest.permission.CAMERA)) {
                request.grant(new String[] { PermissionRequest.RESOURCE_VIDEO_CAPTURE });
            } else if (videoRequest == null) {
                videoRequest = request;
                requestPermissions(new String[] { Manifest.permission.CAMERA }, CAMERA_PERMISSION);
            } else request.deny();
        }

        @Override
        public void onPermissionRequestCanceled(PermissionRequest request) {
            if (videoRequest == request) videoRequest = null;
        }

        @Override
        public void onGeolocationPermissionsShowPrompt(String origin, GeolocationPermissions.Callback callback) {
            if (!PortalPolicy.isOrigin(origin) || !PortalPolicy.isPage(web.getUrl())) callback.invoke(origin, false, false);
            else if (hasLocation()) callback.invoke(origin, true, false);
            else if (locationCallback == null) {
                locationCallback = callback;
                locationOrigin = origin;
                requestPermissions(new String[] { Manifest.permission.ACCESS_COARSE_LOCATION, Manifest.permission.ACCESS_FINE_LOCATION }, LOCATION_PERMISSION);
            } else callback.invoke(origin, false, false);
        }
    }
}
