# 华庭建设 · 安全质量管理

线上入口：[华庭安全质量后台](https://alphaazure.top/anquan/)。

- `frontend-vben/`：基于 Vue Vben Admin 5.7 的管理后台和手机 Web；开发命令见 [前端 README](frontend-vben/README.md)。
- `app/`：FastAPI 接口与安全日志模板。数据库、现场照片和运行凭据保留在服务器，未随代码发布。
- `web-shell/android/`：Android 套壳。安装包和构建步骤见 [Android README](web-shell/README.md)。

## 部署 Web

部署目录需要自己的 `.env`，参照 `.env.example`。线上反向代理使用 `/anquan/` 前缀时设置 `VITE_BASE_PATH=/anquan/`；代理应剥离前缀并转发到 Compose 服务的端口。升级前请备份 `data/` 和 `uploads/`，保留原 `.env` 与挂载目录，然后执行 `docker compose up -d --build`。

Android 套壳从线上加载 Web，不打包网页静态文件。修改业务页面时发布 Web 即可，只有修改 Android 原生代码、应用图标等时才需要重新安装 APK。
