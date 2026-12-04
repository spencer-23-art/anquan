<script lang="ts" setup>
import { computed, onMounted, ref } from 'vue';
import { Page } from '@vben/common-ui';
import { useUserStore } from '@vben/stores';
import { Alert, Button, Card, Statistic, Tag } from 'ant-design-vue';
import { Bell, ClipboardCheck, ClipboardList, HardHat, RotateCw, ShieldCheck, Users } from '@vben/icons';
import { dateTime, getTaskList, isSuperAdminRole, taskStatus, today } from '#/api/fieldwork';
import { requestClient } from '#/api/request';
import { useRecords } from './useRecords';

const users = useUserStore();
const { rows: tasks, loading, load, failed } = useRecords(getTaskList);
const warnings = ref<number>();
const pendingUsers = ref<number>();
const isSuperAdmin = computed(() => isSuperAdminRole(users.userRoles));
const myPendingCount = computed(() =>
  tasks.value.filter((task) => String(task.assignee_id) === users.userInfo?.userId && task.status !== 'completed').length,
);
const overview = computed(() => [
  { text: '待执行任务', value: failed.value || loading.value ? '—' : tasks.value.filter((task) => task.status !== 'completed').length, icon: ClipboardList, color: 'text-blue-500', path: '/dashboard' },
  { text: '已完成任务', value: failed.value || loading.value ? '—' : tasks.value.filter((task) => task.status === 'completed').length, icon: ClipboardCheck, color: 'text-green-500', path: '/dashboard?status=completed' },
  { text: '作业票预警', value: warnings.value ?? '—', icon: Bell, color: 'text-orange-500', path: '/permits' },
  isSuperAdmin.value
    ? { text: '账号待审核', value: pendingUsers.value ?? '—', icon: Users, color: 'text-violet-500', path: '/approvals' }
    : { text: '指派给我待办', value: failed.value || loading.value ? '—' : myPendingCount.value, icon: Users, color: 'text-violet-500', path: '/dashboard?mine=1' },
]);
const quickLinks = computed(() => [
  { title: '安全控制', path: '/ai-chat', icon: ShieldCheck, color: 'text-blue-500' },
  { title: '质量控制', path: '/quality-control', icon: ClipboardCheck, color: 'text-green-500' },
  { title: '作业许可', path: '/permits', icon: HardHat, color: 'text-orange-500' },
  isSuperAdmin.value
    ? { title: '用户与授权', path: '/approvals', icon: Users, color: 'text-violet-500' }
    : { title: '工人管理', path: '/edu/dashboard', icon: Users, color: 'text-violet-500' },
]);
async function loadIndicators() {
  const permits = await requestClient.get<unknown[]>('/permits/warnings').catch(() => undefined);
  warnings.value = permits?.length;
  if (isSuperAdmin.value) {
    const accounts = await requestClient.get<unknown[]>('/users/pending').catch(() => undefined);
    pendingUsers.value = accounts?.length;
  } else {
    pendingUsers.value = undefined;
  }
}
onMounted(loadIndicators);
</script>

<template>
  <Page header-class="items-center px-4 py-2.5 md:px-6 md:py-4" content-class="p-3 sm:p-4">
    <template #title><h1 class="text-lg font-semibold">工作概览</h1></template>
    <template #extra><Button :loading="loading" aria-label="刷新数据" @click="load(); loadIndicators()"><template #icon><RotateCw :size="16" /></template></Button></template>
    <div class="grid min-w-0 gap-3 md:gap-4">
      <Card>
        <div class="flex items-center gap-3">
          <img :src="users.userInfo?.avatar" class="size-10 shrink-0 rounded-lg md:size-12" alt="" width="48" height="48" />
          <div class="min-w-0 grow">
            <h2 class="text-base font-semibold [overflow-wrap:anywhere] md:text-xl">你好，{{ users.userInfo?.realName }}</h2>
            <p class="text-muted-foreground mt-1 text-sm">{{ today() }} · 华庭建设</p>
          </div>
        </div>
      </Card>
      <div class="grid min-w-0 grid-cols-2 gap-2 md:gap-4 xl:grid-cols-4">
        <RouterLink v-for="item in overview" :key="item.path" :to="item.path" class="block min-w-0">
          <Card size="small" hoverable><Statistic :title="item.text" :value="item.value"><template #prefix><component :is="item.icon" :class="item.color" :size="21" /></template></Statistic></Card>
        </RouterLink>
      </div>
      <div class="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-3 md:gap-4 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Card title="最近任务">
          <template #extra><RouterLink class="text-primary" to="/dashboard">全部任务</RouterLink></template>
          <Alert v-if="failed" type="error" message="任务加载失败" />
          <p v-else-if="!tasks.length" class="text-muted-foreground">{{ loading ? '正在加载…' : '暂无任务' }}</p>
          <ul v-else class="divide-border divide-y">
            <li v-for="task in tasks.slice(0, 6)" :key="task.id" class="grid min-w-0 items-start gap-1.5 py-3 md:flex md:items-center md:gap-3">
              <div class="min-w-0 grow [overflow-wrap:anywhere]"><RouterLink :to="{ path: '/dashboard', query: { task: task.id } }" class="text-primary block font-medium">{{ task.title }}</RouterLink>
                <span class="text-muted-foreground text-xs">{{ task.area?.name || '—' }} · {{ task.assignee?.real_name || '—' }} · {{ dateTime(task.created_at) }}</span></div>
              <div><Tag :color="taskStatus[task.status]?.color">{{ taskStatus[task.status]?.text }}</Tag></div>
            </li>
          </ul>
        </Card>
        <Card title="快捷入口">
          <div class="grid grid-cols-2 gap-2">
            <RouterLink v-for="item in quickLinks" :key="item.path" :to="item.path" class="hover:bg-accent flex min-h-20 flex-col items-center justify-center gap-2 rounded-md text-center">
              <component :is="item.icon" :class="item.color" :size="22" /> {{ item.title }}
            </RouterLink>
          </div>
        </Card>
      </div>
    </div>
  </Page>
</template>
