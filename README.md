# 华庭建设 · 安全质量管理

线上入口：[华庭安全质量后台](https://alphaazure.top/anquan/)。

- `frontend-vben/`：基于 Vue Vben Admin 5.7 的管理后台和手机 Web；开发命令见 [前端 README](frontend-vben/README.md)。
- `app/`：FastAPI 接口与安全日志模板。数据库、现场照片和运行凭据保留在服务器，未随代码发布。
- `app/edu/` 和 `frontend-vben/apps/web-antd/src/views/edu/`：工人管理，包含三级安全教育，随主站部署。它不是旧的独立 `peixun` 服务。
- `web-shell/android/`：Android 套壳。安装包和构建步骤见 [Android README](web-shell/README.md)。

手机端使用当前 Vben Web、iPhone 主屏幕 Web App 或 Android 套壳。Expo 已停用；旧 `frontend/` 不是当前发布入口。

## 部署 Web

部署目录需要自己的 `.env`，参照 `.env.example`。线上反向代理使用 `/anquan/` 前缀时设置 `VITE_BASE_PATH=/anquan/`；代理应剥离前缀并转发到 Compose 服务的端口。升级前请备份 `data/` 和 `uploads/`，保留原 `.env` 与挂载目录，然后执行 `docker compose up -d --build`。

Android 套壳从线上加载 Web，不打包网页静态文件。修改业务页面时发布 Web 即可，只有修改 Android 原生代码、应用图标等时才需要重新安装 APK。

## PWA 安装与验收

1. **iPhone Safari**：打开部署后的 HTTPS 首页，选择「分享 → 添加到主屏幕」，如系统显示「作为 Web App 打开」，请保持开启。回到主屏幕，点击「华庭建设」图标，应无 Safari 地址栏和底部工具栏。如旧图标是以书签方式添加的，请重新添加；新图标首次打开可能需要重新登录。
2. **登录与安全区**：打开登录页和任务深层地址，确认登录后仍在站内，并回到对应页面。竖屏与横屏各试一次，检查菜单按钮、左侧导航、偏好设置、弹窗和照片预览按钮不被刘海、灵动岛或底部 Home Indicator 遮挡。
3. **Android**：Chrome 用菜单安装 Web App，检查启动、图标与登录；现有套壳 App 直接重新打开线上网页，确认导航、拍照上传和返回行为无变化，无需重打包。
4. **HTTPS 与更新**：在浏览器开发者工具确认 `manifest.webmanifest` 返回 `application/manifest+json`，且 `id`、`start_url`、`scope` 都等于部署入口（如 `/anquan/`）。`sw.js` 必须直接返回 JavaScript，注册范围跟随部署入口。反向代理不要给 HTML、Manifest、`sw.js`、`_app.config.js` 和 PWA 图标覆盖长期缓存；发布后重新打开应用应加载新页面。

保持 `VITE_PWA=false`。项目用 Vite 生成自己的 Manifest，不启用 Vben 默认的 Workbox 离线缓存。Service Worker 不拦截请求，业务页面、登录和巡检照片都走网络；它保留稳定的注册路径供以后接入 Web Push 或角标。本次不请求通知权限。iOS 的 Web Push 和角标需要在支持的系统版本上用已安装的主屏幕 Web App 测试。
