import type { Plugin } from 'vite';

import { defineConfig } from '@vben/vite-config';

function pwaManifest(): Plugin {
  const filename = 'manifest.webmanifest';
  let base = '/';
  let manifest = '';

  return {
    name: 'huating-pwa-manifest',
    configResolved(config) {
      base = new URL(config.base, 'https://pwa.invalid/').pathname;
      manifest = JSON.stringify({
        id: base,
        name: '华庭建设',
        short_name: '华庭建设',
        lang: 'zh-CN',
        start_url: base,
        scope: base,
        display: 'standalone',
        theme_color: '#ffffff',
        background_color: '#ffffff',
        icons: [
          { src: 'pwa/icon-192.png', sizes: '192x192', type: 'image/png' },
          { src: 'pwa/icon-512.png', sizes: '512x512', type: 'image/png' },
          { src: 'pwa/icon-maskable-512.png', sizes: '512x512', type: 'image/png', purpose: 'maskable' },
        ],
      }, null, 2);
    },
    configureServer(server) {
      server.middlewares.use(`${base}${filename}`, (_request, response) => {
        response.setHeader('Content-Type', 'application/manifest+json');
        response.setHeader('Cache-Control', 'no-cache');
        response.end(manifest);
      });
    },
    generateBundle() {
      this.emitFile({ type: 'asset', fileName: filename, source: manifest });
    },
  };
}

export default defineConfig(async () => ({
  application: {},
  vite: {
    ...(process.env.VITE_BASE ? { base: process.env.VITE_BASE } : {}),
    plugins: [pwaManifest()],
    server: {
      host: '127.0.0.1',
      strictPort: true,
      proxy: {
        '/api': {
          changeOrigin: true,
          target: process.env.SAFEINSPECT_DEV_API || 'http://127.0.0.1:8002',
        },
      },
    },
  },
}));
