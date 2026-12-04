# 华庭建设 Android

[下载安装 APK](https://github.com/spencer-23-art/anquan/releases/latest/download/huating-safeinspect.apk) · [构建记录](https://github.com/spencer-23-art/anquan/actions/workflows/android-apk.yml)

Android 套壳仅在应用内打开 https://alphaazure.top/anquan/，以当前线上 Web 为准。重新打开应用可加载最新页面，无需为网页改动安装新的 APK。Android 7 起可安装，建议使用最新的 Android System WebView。

应用使用提供的 `logo2.png` 作为启动器图标。支持高刷的设备会收到系统刷新率偏好；实际刷新率由系统、WebView 与省电设置决定。Expo 客户端已停止维护，Android 客户端只发布套壳 APK。后续 APK 使用同一证书签名，可以覆盖升级。

## 构建

GitHub Actions 在原生代码变化时自动签名并发布 APK，也可手动运行 **Android APK**。发布依赖 Actions Secrets：`ANDROID_SIGNING_KEYSTORE`、`ANDROID_SIGNING_PASSWORD`。不要更换签名证书或把它提交到仓库。

本地测试使用 JDK 17、Gradle 8.11.1 和 Android SDK 35：

```sh
cd web-shell/android
gradle testDebugUnitTest assembleDebug
```

本地调试包不使用发布签名，不能覆盖已经安装的发布包。
