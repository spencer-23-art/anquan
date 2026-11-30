package com.huating.safeinspect;

import android.content.ClipData;
import android.content.Intent;
import android.net.Uri;
import android.util.Base64;
import android.webkit.URLUtil;
import android.webkit.WebView;
import android.widget.Toast;

import androidx.core.content.FileProvider;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.io.IOException;
import java.util.Collections;
import java.util.Locale;
import java.util.UUID;

final class PortalDownloads {
    private static final int MAX_BYTES = 24 * 1024 * 1024;
    private static final String WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
    private static final String PDF = "application/pdf";
    private static final String READ_BLOB = """
        async (address, name, limit) => {
          try {
            const file = await (await fetch(address)).blob();
            if (!file.size || file.size > limit) throw new Error('Invalid export size');
            const reader = new FileReader();
            reader.onload = () => window.HuatingExport.postMessage(JSON.stringify({
              name, content: String(reader.result).split(',')[1]
            }));
            reader.onerror = () => window.HuatingExport.postMessage('');
            reader.readAsDataURL(file);
          } catch {
            window.HuatingExport.postMessage('');
          }
        }
        """;

    private final MainActivity activity;
    private final WebView web;

    PortalDownloads(MainActivity activity, WebView web) {
        this.activity = activity;
        this.web = web;
    }

    void install() {
        boolean supported = WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER);
        if (supported) {
            WebViewCompat.addWebMessageListener(web, "HuatingExport", Collections.singleton(PortalPolicy.ORIGIN),
                (view, message, origin, isMainFrame, reply) -> {
                    if (!isMainFrame || !PortalPolicy.isOrigin(origin.toString()) || !PortalPolicy.isPage(view.getUrl())) return;
                    String data = message.getData();
                    if (data == null || data.isEmpty() || data.length() > MAX_BYTES * 4 / 3 + 1024) {
                        failed();
                        return;
                    }
                    new Thread(() -> saveAndShare(data), "document-export").start();
                });
        }
        web.setDownloadListener((address, userAgent, disposition, mime, length) -> {
            if (!PortalPolicy.isPage(web.getUrl()) || address == null) return;
            if (address.startsWith("blob:") && PortalPolicy.isOrigin(address.substring(5))) {
                if (!supported) { failed(); return; }
                String name = URLUtil.guessFileName(address, disposition, mime);
                web.evaluateJavascript("(" + READ_BLOB + ")(" + JSONObject.quote(address) + ","
                    + JSONObject.quote(name) + "," + MAX_BYTES + ")", null);
            } else if (PortalPolicy.isPage(address)) {
                activity.openInBrowser(Uri.parse(address));
            }
        });
    }

    private void saveAndShare(String raw) {
        try {
            JSONObject payload = new JSONObject(raw);
            byte[] bytes = Base64.decode(payload.getString("content"), Base64.DEFAULT);
            if (bytes.length < 4 || bytes.length > MAX_BYTES) throw new IOException("Invalid export size");
            final boolean pdf = bytes[0] == '%' && bytes[1] == 'P' && bytes[2] == 'D' && bytes[3] == 'F';
            if (!pdf && !(bytes[0] == 'P' && bytes[1] == 'K' && bytes[2] == 3 && bytes[3] == 4)) throw new IOException("Unsupported export");
            String extension = pdf ? ".pdf" : ".docx";
            String name = payload.optString("name", "export").replaceAll("[^\\p{L}\\p{N} ._()-]", "_").trim();
            if (name.isEmpty() || name.startsWith(".")) name = "export";
            if (!name.toLowerCase(Locale.ROOT).endsWith(extension)) name += extension;
            if (name.length() > 100) name = name.substring(0, 95) + extension;
            File directory = new File(activity.getCacheDir(), "exports/" + UUID.randomUUID());
            if (!directory.mkdirs()) throw new IOException("Cannot create export directory");
            File document = new File(directory, name);
            try (java.io.FileOutputStream output = new java.io.FileOutputStream(document)) { output.write(bytes); }
            Uri uri = FileProvider.getUriForFile(activity, activity.getPackageName() + ".files", document);
            activity.runOnUiThread(() -> {
                if (activity.isFinishing() || activity.isDestroyed()) return;
                Intent send = new Intent(Intent.ACTION_SEND).setType(pdf ? PDF : WORD).putExtra(Intent.EXTRA_STREAM, uri);
                send.setClipData(ClipData.newRawUri("export", uri));
                send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                activity.startActivity(Intent.createChooser(send, activity.getString(R.string.export_file)));
            });
        } catch (IOException | JSONException | IllegalArgumentException ignored) {
            activity.runOnUiThread(this::failed);
        }
    }

    private void failed() {
        Toast.makeText(activity, R.string.export_failed, Toast.LENGTH_SHORT).show();
    }
}
