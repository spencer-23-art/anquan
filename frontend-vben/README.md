# 华庭建设 Web 管理后台

基于 [Vue Vben Admin v5.7.0](https://github.com/vbenjs/vue-vben-admin/tree/v5.7.0)
的 Ant Design Vue 版本。上游代码遵循 [MIT 许可证](./LICENSE)。

- 业务路由在 `apps/web-antd/src/router/routes/modules/huating.ts`。
- 业务页面在 `apps/web-antd/src/views/huating/`，复用 Vben 的布局、菜单权限、页签和主题。
- HTTP 客户端通过同源 `/api` 接入项目的 FastAPI 服务。

在此目录使用 Node.js 24 和 pnpm：

```sh
pnpm install --frozen-lockfile
pnpm -F @vben/web-antd run dev
pnpm -F @vben/web-antd run typecheck
pnpm -F @vben/web-antd run build
```

开发端口为 5175。开发代理由 `SAFEINSPECT_DEV_API` 指定，默认指向
`http://127.0.0.1:8002`。Docker 通过 `VITE_BASE_PATH` 指定生产前缀，
例如 `/anquan/`，并将 Vben 构建产物作为 FastAPI 静态资源。
