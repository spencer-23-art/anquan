import { defineOverridesPreferences } from '@vben/preferences';

const logo = import.meta.env.BASE_URL + 'huating-icon.png';

export const overridesPreferences = defineOverridesPreferences({
  app: {
    accessMode: 'frontend',
    defaultAvatar: logo,
    defaultHomePath: '/dashboard',
    enableCheckUpdates: false,
    enablePreferences: false,
    enableRefreshToken: false,
    locale: 'zh-CN',
    loginExpiredMode: 'page',
    name: '华庭安全质量',
    timezone: 'Asia/Shanghai',
  },
  logo: { source: logo },
  theme: { mode: 'light' },
  widget: { languageToggle: false, lockScreen: false },
});
