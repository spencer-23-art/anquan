import { RequestClient } from '@vben/request';
import { useAccessStore } from '@vben/stores';
import { message } from 'ant-design-vue';
import { useAuthStore } from '#/store';

const baseURL = import.meta.env.BASE_URL.replace(/\/$/, '') + '/api';

export const baseRequestClient = new RequestClient({ baseURL, timeout: 20_000 });
export const requestClient = new RequestClient({ baseURL, timeout: 30_000 });

requestClient.addRequestInterceptor({
  fulfilled(config) {
    const token = useAccessStore().accessToken;
    if (token) config.headers.Authorization = 'Bearer ' + token;
    if (config.data instanceof FormData) config.headers.delete('Content-Type');
    return config;
  },
});

requestClient.addResponseInterceptor({
  fulfilled: (response) => response.data,
  rejected: (error) => {
    if (error.code === 'ERR_CANCELED') throw error;
    if (error.response?.status === 401) {
      void useAuthStore().logout();
    } else {
      const detail = error.response?.data?.detail;
      message.error(typeof detail === 'string' ? detail : '请求失败，请稍后重试');
    }
    throw error;
  },
});
