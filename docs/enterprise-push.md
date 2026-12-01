# 企业统一推送接入

现有服务保持不变：业务页 `https://alphaazure.top/enterprise-push/`、API `/push/v1/`、Android 长连接 `/push/stream`、App ID `demo`。本接入只复用现有服务，不增加推送服务器、消息缓存或 FCM 依赖。

## 业务后端

用现有业务登录接口取得访问令牌。以下地址均在原业务站点的 `/anquan/api/enterprise-push/` 下，使用业务 Bearer Token，不接受 APP_KEY 或目标用户名作为请求参数。

| 方法和路径 | 权限 | JSON |
|---|---|---|
| POST `devices` | 已批准的 `alice` 本人 | `{ "kind": "web" }` 或 `{ "kind": "android" }` |
| POST `publish` | 管理员，固定发给已批准的 `alice` | `{ "title": "工单更新", "message": "工单 42 有新的处理结果", "click": "/enterprise-push/?ticket=42" }` |

每次签发生成一个有效 7 天的新设备凭据。只有这次 `201` 响应包含明文 `deviceKey`，不提供找回或查询接口；业务库只保存 SHA-256 摘要、设备 ID、业务用户、类型与到期时间。遗失时签发新设备；如需撤销旧设备，使用既有推送系统的设备撤销流程。不要用命令行打印签发响应，不在日志、截图或聊天中传输凭据。Web 绑定后使用服务端返回的 HttpOnly Cookie，不在 JS 存储中保存密钥。Android 仅在 AAR 的本机私有配置中保存本机设备密钥，宿主禁止备份。

### 部署

由运维用现有密钥管理方式把 `demo` 的 APP_KEY 安装到服务器上的独立文件，例如 `/etc/anquan/secrets/enterprise_push_app_key`。文件权限设为 `0600`，保留终止换行即可。不要将此文件放在仓库或 Docker 构建目录，也不要记录请求头、响应体。确认业务库已有正确且获批准的 `alice` 账号。

```sh
cd /path/to/anquan
export VITE_BASE_PATH=/anquan/
export ENTERPRISE_PUSH_KEY_PATH=/etc/anquan/secrets/enterprise_push_app_key
docker compose -f docker-compose.yml -f docker-compose.push.yml config --quiet
docker compose -f docker-compose.yml -f docker-compose.push.yml up -d --build app
```

向现有推送部署目录挂载的 `pwa/` 同步仓库 `deploy/enterprise-push/pwa/` 下的三个改动文件。部署命令示例（替换实际目录及 SSH 主机别名；不要同步密钥目录）：

```sh
rsync -av deploy/enterprise-push/pwa/{index.html,app.js,push-client.js} ops-host:/opt/enterprise-push/pwa/
```

不覆盖 `sw.js` 或 `push-worker.js`，不修改根站点、Nginx、原业务 Worker 或 `/push/` 路由。确保存量代理仍向原推送服务转发 `Host` 和 `Origin`，而且不缓存 PWA 登录与签发响应。部署 PWA 静态文件时不需要重建推送容器。

## Android 宿主构建

普通 Gradle 构建仍可不带推送。GitHub Actions 的签名 APK 启用了推送，并沿用宿主包名和图标；AAR 要求 Android 8.0/API 26，构建需 SDK 36 和 Gradle 8.11.1。可在现有签名环境执行：

```powershell
cd web-shell/android
gradle --no-daemon testReleaseUnitTest assembleRelease "-PenterprisePushAar=$PWD/app/libs/enterprise-push-0.1.0.aar"
```

正式升级使用原宿主签名和递增的 `-PappVersionCode`。安装后长按「华庭建设」图标，打开「企业通知」。点击「通知设备设置」，输入 kind=android 的密钥并授予通知权限。若系统桌面不展示长按快捷方式，可先用提供的测试 APK 验收。先用测试 APK 时，输入 Origin `https://alphaazure.top`，不要带路径；业务 WebView 由 SDK 宿主打开 `/enterprise-push/`。

## 验收

1. 未绑定设备请求 `GET /push/v1/inbox` 应为 401。用测试设备确认 Web 密钥不能作为 Android Bearer 使用，Android 密钥不能作为 Web 登录凭据，且收件箱只包含绑定用户的数据。
2. iPhone/iPad（16.4+）在 Safari 添加主屏幕，从图标启动，用 Web 密钥绑定，再点击「开启通知」。发布测试消息，确认系统通知、未读角标和工单参数跳转。在任意一端标记已读，另一端刷新时应同步。
3. Android 用测试设备验证通知渠道、横幅、锁屏、声音/震动、点击进入 WebView、断网重连后的补拉，以及通过 JSBridge 的已读同步。强退或进程被系统彻底杀死后，长连接不保证工作；回到应用前台手动恢复。
4. 华为、荣耀、小米、OPPO、vivo、魅族数字角标均待真机验证。宿主未启用试验性厂商角标适配。
