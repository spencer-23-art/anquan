<script lang="ts" setup>
import type { NotificationItem } from '@vben/layouts';
import { computed, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { BasicLayout, Notification, UserDropdown } from '@vben/layouts';
import { useUserStore } from '@vben/stores';
import { requestClient } from '#/api/request';
import { useAuthStore } from '#/store';

const auth = useAuthStore();
const users = useUserStore();
const router = useRouter();
const roleNames: Record<string, string> = { admin: '管理员', inspector: '安全员', constructor: '施工员', external: '其他单位' };
const role = computed(() => users.userRoles[0] || '');
const warnings = ref<NotificationItem[]>([]);
const menus = computed(() => role.value === 'admin' ? [{
  icon: 'lucide:settings', text: '系统设置', handler: () => router.push('/settings'),
}] : []);
onMounted(async () => {
  if (role.value !== 'admin') return;
  try {
    const data = await requestClient.get<Array<{permit_id: number; area_name: string; responsible_person: string; end_time: string; status: string}>>('/permits/warnings');
    warnings.value = data.map((permit) => ({
      id: permit.permit_id, avatar: import.meta.env.BASE_URL + 'huating-icon.png',
      date: permit.end_time, isRead: false, link: '/permits',
      title: permit.status === 'expired' ? '作业票已过期' : '作业票即将到期',
      message: permit.area_name + ' · ' + permit.responsible_person,
    }));
  } catch { /* The permit page can be refreshed independently. */ }
});
</script>

<template>
  <BasicLayout @clear-preferences-and-logout="auth.logout">
    <template #user-dropdown>
      <UserDropdown :avatar="users.userInfo?.avatar" :menus="menus"
        :text="users.userInfo?.realName" :description="roleNames[role]"
        @logout="auth.logout" @clear-preferences-and-logout="auth.logout" />
    </template>
    <template #notification>
      <Notification v-if="role === 'admin'" :dot="warnings.some((item) => !item.isRead)" :notifications="warnings"
        @clear="warnings = []" @make-all="warnings.forEach((item) => item.isRead = true)"
        @read="(item) => item.isRead = true" @remove="(item) => warnings = warnings.filter((entry) => entry.id !== item.id)"
        @on-click="(item) => router.push(item.link || '/permits')" @view-all="router.push('/permits')" />
    </template>
  </BasicLayout>
</template>
