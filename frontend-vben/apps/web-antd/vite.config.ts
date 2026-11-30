import { defineConfig } from '@vben/vite-config';

export default defineConfig(async () => ({
  application: {},
  vite: {
    ...(process.env.VITE_BASE ? { base: process.env.VITE_BASE } : {}),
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
