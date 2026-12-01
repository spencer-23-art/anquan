# 企业统一推送接入

现有服务保持不变：业务页 `https://alphaazure.top/enterprise-push/`、API `/push/v1/`、Android 长连接 `/push/stream`、App ID `demo`。本接入只复用现有服务，不增加推送服务器、消息缓存或 FCM 依赖。

## 业务后端

用现有业务登录接口取得访问令牌。以下地址均在原业务站点的 `/anquan/api/enterprise-push/` 下，使用业务 Bearer Token，不接受 APP_KEY 或目标用户名作为请求参数。

| 方法和路径 | 权限 | JSON |
|---|---|---|
| POST `devices` | 已启用且已开通任务通知的安全员或施工员本人 | `{ "kind": "web" }` 或 `{ "kind": "android" }` |
| POST `publish` | 管理员手工测试接口，日常下发不需要调用 | `{ "recipient_id": 42, "title": "任务通知", "message": "你有一项新任务", "click": "/enterprise-push/?task=123" }` |

管理员用原来的任务下发流程即可。手动、安全分析、质量分析及从分析记录重新下发，均在保存任务时为数据库中实际的执行人登记通知。后台每 15 秒检查待发送记录；发送失败约 90 秒后重试，最长 24 小时。通知正文不包含现场内容，且只有对应执行人的推送身份能够收取。接收人从自己的业务账号进入「工作台 → 任务通知」签发设备密钥，不使用 `alice`。不会向旧任务补发。

每次签发生成一个有效 7 天的新设备凭据。只有这次 `201` 响应包含明文 `deviceKey`，不提供找回或查询接口；业务库只保存 SHA-256 摘要、设备 ID、业务用户、类型与到期时间。遗失时签发新设备；如需撤销旧设备，使用既有推送系统的设备撤销流程。不要用命令行打印签发响应，不在日志、截图或聊天中传输凭据。Web 绑定后使用服务端返回的 HttpOnly Cookie，不在 JS 存储中保存密钥。Android 仅在 AAR 的本机私有配置中保存本机设备密钥，宿主禁止备份。

### 部署

由运维用现有密钥管理方式把 `demo` 的 APP_KEY 安装到服务器上的独立文件，例如 `/etc/anquan/secrets/enterprise_push_app_key`。文件权限设为 `0600`，保留终止换行即可。不要将此文件放在仓库或 Docker 构建目录，也不要记录请求头、响应体。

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

### 同步人员

推送服务内部仍使用人员名单，但不需要为每个新用户手动更新。发布业务镜像后，在同一 Linux 主机安装名单同步服务和定时器。先备份推送服务已有的受保护运行配置；服务读取这套生产配置，不使用示例配置。脚本和单位文件应由 root 所有，不允许普通账号写入，不把 Docker 管理权限交给业务容器。以下路径与现有服务器布局一致。

```sh
cd /opt/anquan
sudo install -o root -g root -m 0644 deploy/enterprise-push/anquan-push-roster.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl start anquan-push-roster.service
sudo systemctl enable --now anquan-push-roster.timer
sudo systemctl list-timers anquan-push-roster.timer
```

首次同步或名单实际变化时才重载推送容器，不重启根站点或业务应用。每次运行后约 1 分钟检查一次；新注册且完成审批、安全员/施工员岗位授权的账号自动开通，用户仍需要绑定自己的设备并授权通知。停用或调离岗位会从推送名单移除。同步不会轮换 APP_KEY、VAPID 密钥、其他租户或已有人员的推送身份。

## iPhone 主屏幕入口

- 「华庭建设」业务入口是 `https://alphaazure.top/anquan/`，Manifest 的启动路径和范围必须是 `/anquan/`，并以 JSON 类型返回。部署后，若已有旧图标，移除该旧快捷方式后从这个完整地址重新添加；有「作为 Web App 打开」选项时保持开启。
- 「企业通知」入口是 `https://alphaazure.top/enterprise-push/`，仍独立安装，保留原推送 Worker。不能用网站根地址代替任一入口。从通知中心明确点击「打开任务」会进入另一范围，iOS 可能显示浏览器控件；这不同于从「华庭建设」图标直接打开业务入口。

## Android 宿主构建

普通 Gradle 构建仍可不带推送。GitHub Actions 的签名 APK 启用了推送，并沿用宿主包名和图标；AAR 要求 Android 8.0/API 26，构建需 SDK 36 和 Gradle 8.11.1。可在现有签名环境执行：

```powershell
cd web-shell/android
gradle --no-daemon testReleaseUnitTest assembleRelease "-PenterprisePushAar=$PWD/app/libs/enterprise-push-0.1.0.aar"
```

正式升级使用原宿主签名和递增的 `-PappVersionCode`。安装后长按「华庭建设」图标，打开「企业通知」。点击「通知设备设置」，输入 kind=android 的密钥并授予通知权限。若系统桌面不展示长按快捷方式，可先用提供的测试 APK 验收。先用测试 APK 时，输入 Origin `https://alphaazure.top`，不要带路径；业务 WebView 由 SDK 宿主打开 `/enterprise-push/`。

## 验收

1. 未绑定设备请求 `GET /push/v1/inbox` 应为 401。用测试设备确认 Web 密钥不能作为 Android Bearer 使用，Android 密钥不能作为 Web 登录凭据，且收件箱只包含绑定用户的数据。
2. iPhone/iPad（16.4+）在 Safari 添加主屏幕，从图标启动，用 Web 密钥绑定，再点击「开启通知」。分别给两名工作人员下发任务，确认通知和未读角标不串号，点击通知进入通知中心后可打开对应任务。同一人的 Web/Android 已读状态会同步，不影响其他人的状态。
3. Android 用测试设备验证通知渠道、横幅、锁屏、声音/震动、点击进入 WebView、断网重连后的补拉，以及通过 JSBridge 的已读同步。强退或进程被系统彻底杀死后，长连接不保证工作；回到应用前台手动恢复。
4. 华为、荣耀、小米、OPPO、vivo、魅族数字角标均待真机验证。宿主未启用试验性厂商角标适配。
