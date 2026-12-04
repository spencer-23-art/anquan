<script lang="ts" setup>
import { computed, ref, watch } from 'vue';
import { Page } from '@vben/common-ui';
import { useUserStore } from '@vben/stores';
import { Alert, Button, Card, Select, Space, message } from 'ant-design-vue';
import ResponsiveTable from './ResponsiveTable.vue';
import { dateTime, download, getUsers, isDispatcherRole, today } from '#/api/fieldwork';
import { requestClient } from '#/api/request';
import { useRecords } from './useRecords';

const account = useUserStore();
const admin = computed(() => isDispatcherRole(account.userRoles));
const date = ref(today());
const subjectId = ref<number>();
const busy = ref(false);
const users = useRecords(async () =>
  admin.value
    ? (await getUsers('approved')).filter(
        (user) => (user.role === 'inspector' || user.role === 'production_manager') && user.status === 'approved',
      )
    : [],
);
const history = useRecords(() => requestClient.get<Array<{id: number; log_date: string; created_at: string; subject_user: {real_name: string}; exported_by: {real_name: string}}>>(
  '/safety-logs/history', { params: { user_id: subjectId.value } },
));
watch(subjectId, () => { void history.load(); });
const columns = [
  { title: '巡查日期', dataIndex: 'log_date' },
  { title: '安全员', dataIndex: ['subject_user', 'real_name'] },
  { title: '导出人', dataIndex: ['exported_by', 'real_name'] },
  { title: '导出时间', key: 'created' },
];

function coordinates(): Promise<{ lat?: number; lon?: number }> {
  return new Promise((resolve) => {
    if (!navigator.geolocation) { resolve({}); return; }
    navigator.geolocation.getCurrentPosition(({ coords }) => resolve({ lat: coords.latitude, lon: coords.longitude }),
      () => resolve({}), { timeout: 8000, maximumAge: 600_000 });
  });
}

async function generate(share: boolean) {
  if (!date.value || (admin.value && !subjectId.value) || busy.value) return;
  busy.value = true;
  try {
    const geo = await coordinates();
    const blob = await requestClient.get<Blob>('/safety-logs/generate', {
      responseType: 'blob', timeout: 90_000, params: { log_date: date.value, user_id: subjectId.value, ...geo },
    });
    const name = users.rows.value.find((user) => user.id === subjectId.value)?.real_name || account.userInfo?.realName;
    const filename = ['施工安全日志', name, date.value].filter(Boolean).join('-') + '.docx';
    const file = new File([blob], filename, { type: blob.type });
    if (share && navigator.canShare?.({ files: [file] })) {
      try { await navigator.share({ files: [file], title: '施工安全日志' }); }
      catch (error) { if (!(error instanceof DOMException && error.name === 'AbortError')) download(blob, filename); }
    } else {
      download(blob, filename);
      if (share) message.info('已下载 Word 文档，可通过微信发送');
    }
    await history.load();
  } catch { /* Request errors are shown centrally. */ }
  finally { busy.value = false; }
}
</script>

<template>
  <Page title="施工安全日志">
    <div class="grid gap-4">
      <Card title="生成日志">
        <div class="grid gap-4 md:grid-cols-2">
          <label class="grid gap-2">
            巡查日期 <input v-model="date" class="border-input bg-background h-9 rounded-md border px-3" type="date" :max="today()" />
          </label>
          <label v-if="admin" class="grid gap-2">安全员
            <Select v-model:value="subjectId" show-search option-filter-prop="label" :loading="users.loading.value"
              :options="users.rows.value.map((user) => ({ value: user.id, label: user.real_name || user.username }))" />
          </label>
        </div>
        <Space class="mt-4" wrap>
          <Button type="primary" :disabled="!date || (admin && !subjectId)" :loading="busy" @click="generate(false)">生成并下载</Button>
          <Button :disabled="!date || (admin && !subjectId)" :loading="busy" @click="generate(true)">生成并分享</Button>
        </Space>
      </Card>
      <Card title="导出历史">
        <template #extra><Button :loading="history.loading.value" @click="history.load">刷新</Button></template>
        <Alert v-if="history.failed.value" type="error" message="导出历史加载失败" />
        <ResponsiveTable :columns="columns" :data-source="history.rows.value" :loading="history.loading.value" :scroll="{ x: 560 }" row-key="id">
          <template #bodyCell="{ column, record }"><template v-if="column.key === 'created'">{{ dateTime(record.created_at) }}</template></template>
        </ResponsiveTable>
      </Card>
    </div>
  </Page>
</template>
