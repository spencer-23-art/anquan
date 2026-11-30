import type { Router } from 'vue-router';
import { LOGIN_PATH } from '@vben/constants';
import { useAccessStore, useUserStore } from '@vben/stores';
import { startProgress, stopProgress } from '@vben/utils';
import { accessRoutes, coreRouteNames } from '#/router/routes';
import { localRedirect, useAuthStore } from '#/store/auth';
import { generateAccess } from './access';

export function createRouterGuard(router: Router) {
  router.beforeEach(async (to) => {
    startProgress();
    const access = useAccessStore();
    const users = useUserStore();
    const auth = useAuthStore();
    auth.restoreSession();
    if (to.path === '/login') return { path: LOGIN_PATH, query: to.query };
    if (to.path === '/register') return '/auth/register';

    if (coreRouteNames.includes(to.name as string)) {
      if (to.path === LOGIN_PATH && access.accessToken) {
        return localRedirect(to.query.redirect, users.userInfo?.homePath || '/dashboard');
      }
      return true;
    }
    if (!access.accessToken) {
      return {
        path: LOGIN_PATH,
        query: to.redirectedFrom?.path === '/' ? {} : { redirect: to.fullPath },
        replace: true,
      };
    }
    if (access.isAccessChecked) return true;

    try {
      const user = users.userInfo || await auth.fetchUserInfo();
      const { accessibleMenus, accessibleRoutes } = await generateAccess({
        roles: user.roles || [],
        router,
        routes: accessRoutes,
      });
      access.setAccessMenus(accessibleMenus);
      access.setAccessRoutes(accessibleRoutes);
      access.setIsAccessChecked(true);
      const target = to.redirectedFrom?.path === '/' ? user.homePath : to.fullPath;
      return { ...router.resolve(target), replace: true };
    } catch {
      access.setAccessToken(null);
      return { path: LOGIN_PATH, replace: true };
    }
  });
  router.afterEach(() => stopProgress());
  router.onError(() => stopProgress());
}
