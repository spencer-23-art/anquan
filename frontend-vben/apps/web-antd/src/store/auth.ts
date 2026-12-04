import type { Recordable, UserInfo } from '@vben/types';
import { ref } from 'vue';
import { useRouter } from 'vue-router';
import { LOGIN_PATH } from '@vben/constants';
import { resetAllStores, useAccessStore, useUserStore } from '@vben/stores';
import { defineStore } from 'pinia';
import { baseRequestClient, requestClient } from '#/api/request';
import { resetStaticRoutes } from '@vben/utils';
import { routes } from '#/router/routes';

const rememberKey = 'huating-vben-remember';
const sessionKey = 'huating-vben-active-session';

interface Account {
  id: number;
  is_super_admin?: boolean;
  real_name: string;
  role: string;
  username: string;
}

function normalizeAccount(account: Account, token: string): UserInfo {
  const roles = [account.role];
  if (account.is_super_admin) {
    roles.push('super_admin');
  }
  return {
    avatar: import.meta.env.BASE_URL + 'huating-icon.png',
    desc: account.role,
    homePath: ['admin', 'project_manager', 'production_manager'].includes(account.role) ? '/overview' : '/dashboard',
    realName: account.real_name || account.username,
    roles,
    token,
    userId: String(account.id),
    username: account.username,
  };
}

export function localRedirect(value: unknown, fallback: string) {
  if (typeof value !== 'string' || !value.startsWith('/') || value.startsWith('//')) return fallback;

  try {
    const origin = window.location.origin;
    if (origin === 'null') return fallback;
    const target = new URL(value, origin);
    if (target.origin !== origin) return fallback;

    const base = new URL(import.meta.env.BASE_URL, origin).pathname.replace(/\/$/, '');
    const path = base && target.pathname.startsWith(`${base}/`)
      ? target.pathname.slice(base.length)
      : target.pathname;
    const decodedPath = decodeURIComponent(path);
    if (decodedPath.startsWith('//') || decodedPath.includes('\\') ||
      /^\/(?:auth|login|register)(?:\/|$)/i.test(decodedPath)) return fallback;

    return `${path}${target.search}${target.hash}`;
  } catch {
    return fallback;
  }
}

export const useAuthStore = defineStore('auth', () => {
  const accessStore = useAccessStore();
  const userStore = useUserStore();
  const router = useRouter();
  const loginLoading = ref(false);

  function restoreSession() {
    if (!localStorage.getItem(rememberKey) && !sessionStorage.getItem(sessionKey)) {
      accessStore.setAccessToken(null);
    }
  }

  async function authLogin(params: Recordable<any>) {
    loginLoading.value = true;
    try {
      const { data } = await baseRequestClient.post<{ data: { access_token: string; user: Account } }>(
        '/auth/login', { username: String(params.username).normalize('NFKC').trim(), password: params.password },
      );
      const userInfo = normalizeAccount(data.user, data.access_token);
      accessStore.setAccessToken(data.access_token);
      userStore.setUserInfo(userInfo);
      sessionStorage.setItem(sessionKey, '1');
      if (params.remember) localStorage.setItem(rememberKey, '1');
      else localStorage.removeItem(rememberKey);
      await router.replace(localRedirect(router.currentRoute.value.query.redirect, userInfo.homePath));
    } finally {
      loginLoading.value = false;
    }
  }

  async function logout() {
    const mediaLogout = import.meta.env.BASE_URL.replace(/\/$/, '') + '/api/edu/auth/media-session';
    void fetch(mediaLogout, { method: 'DELETE', credentials: 'same-origin', keepalive: true }).catch(() => {});
    sessionStorage.removeItem(sessionKey);
    localStorage.removeItem(rememberKey);
    resetAllStores();
    resetStaticRoutes(router, routes);
    if (router.currentRoute.value.path !== LOGIN_PATH) await router.replace(LOGIN_PATH);
  }

  async function fetchUserInfo() {
    const account = await requestClient.get<Account>('/auth/me');
    const userInfo = normalizeAccount(account, accessStore.accessToken || '');
    userStore.setUserInfo(userInfo);
    return userInfo;
  }

  return { $reset: () => { loginLoading.value = false; }, authLogin, fetchUserInfo, loginLoading, logout, restoreSession };
});
