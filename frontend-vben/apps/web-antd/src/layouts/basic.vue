<script lang="ts" setup>
import type { NotificationItem } from '@vben/layouts';
import { computed, onMounted, ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import { BasicLayout, Notification, UserDropdown } from '@vben/layouts';
import { updatePreferences } from '@vben/preferences';
import { useUserStore } from '@vben/stores';
import { isDispatcherRole, isSuperAdminRole, roleLabels } from '#/api/fieldwork';
import { requestClient } from '#/api/request';
import { useAuthStore } from '#/store';

const auth = useAuthStore();
const users = useUserStore();
const router = useRouter();
const role = computed(() => users.userRoles[0] || '');
const isDispatcher = computed(() => isDispatcherRole(users.userRoles));
const isSuperAdmin = computed(() => isSuperAdminRole(users.userRoles));
const warnings = ref<NotificationItem[]>([]);
const menus = computed(() => isSuperAdmin.value ? [{
  icon: 'lucide:settings', text: '系统设置', handler: () => router.push('/settings'),
}] : []);

watch(
  isSuperAdmin,
  (allowed) => {
    updatePreferences({ app: { enablePreferences: allowed } });
  },
  { immediate: true },
);
onMounted(async () => {
  if (!isDispatcher.value) return;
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
        :text="users.userInfo?.realName" :description="roleLabels[role] || role"
        @logout="auth.logout" @clear-preferences-and-logout="auth.logout" />
    </template>
    <template #notification>
      <Notification v-if="isDispatcher" :dot="warnings.some((item) => !item.isRead)" :notifications="warnings"
        @clear="warnings = []" @make-all="warnings.forEach((item) => item.isRead = true)"
        @read="(item) => item.isRead = true" @remove="(item) => warnings = warnings.filter((entry) => entry.id !== item.id)"
        @on-click="(item) => router.push(item.link || '/permits')" @view-all="router.push('/permits')" />
    </template>
  </BasicLayout>
</template>
