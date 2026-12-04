<script lang="ts" setup>
import type { Permit } from '#/api/fieldwork';
import { computed, reactive, ref } from 'vue';
import { Page } from '@vben/common-ui';
import { useUserStore } from '@vben/stores';
import { Alert, Button, Card, Form, FormItem, Input, Modal, Select, Space, Tag, message } from 'ant-design-vue';
import ResponsiveTable from './ResponsiveTable.vue';
import { areaOptions, dateTime, formData, getAreas, isDispatcherRole, permitLabels } from '#/api/fieldwork';
import { requestClient } from '#/api/request';
import PhotoCapture from './PhotoCapture.vue';
import PhotoEvidence from './PhotoEvidence.vue';
import { useRecords } from './useRecords';

const users = useUserStore();
const { rows, loading, failed, load } = useRecords(() => requestClient.get<Permit[]>('/permits'));
const areas = useRecords(getAreas);
const search = ref('');
const filter = ref('');
const open = ref(false);
const saving = ref(false);
const renewal = ref<Permit>();
const renewHistory = ref<Array<{ id: number; created_at: string; old_end_time: string; new_end_time: string; new_photo_url?: string }>>([]);
const renewalOpen = ref(false);
const photo = ref<File>();
const form = reactive({ type: undefined as string | undefined, area_id: undefined as number | undefined, responsible_person: '', description: '' });
const states: Record<string, string> = { pending: '待生效', active: '有效', warning: '临期', expired: '已过期' };
const options = Object.entries(permitLabels).map(([value, label]) => ({ value, label }));
function status(row: Permit) {
  return row.end_time && new Date(row.end_time).getTime() <= Date.now() ? 'expired' : row.status;
}
const owns = (row: Permit) => isDispatcherRole(users.userRoles) || String(row.applicant_id) === users.userInfo?.userId;
const list = computed(() => rows.value.filter((row) =>
  (!filter.value || status(row) === filter.value) &&
  [row.responsible_person, row.area?.name, permitLabels[row.type], row.description].join(' ').includes(search.value.trim()),
).sort((a, b) => {
  const expiredA = status(a) === 'expired';
  const expiredB = status(b) === 'expired';
  if (expiredA !== expiredB) return Number(expiredA) - Number(expiredB);
  const endA = a.end_time ? new Date(a.end_time).getTime() : Infinity;
  const endB = b.end_time ? new Date(b.end_time).getTime() : Infinity;
  return expiredA ? endB - endA : endA - endB;
}));
const columns = [
  { title: '作业票', key: 'type' }, { title: '作业区域', key: 'area' },
  { title: '负责人', dataIndex: 'responsible_person' }, { title: '有效期至', key: 'end' },
  { title: '状态', key: 'status' }, { title: '操作', key: 'action' },
];
const detail = ref<Permit>();
function create() {
  photo.value = undefined;
  Object.assign(form, { type: undefined, area_id: undefined, responsible_person: '', description: '' });
  open.value = true;
}
async function save() {
  if (saving.value) return;
  saving.value = true;
  try {
    await requestClient.post('/permits/manual', formData({ ...form, photo: photo.value }));
    open.value = false;
    await load();
    message.success('作业许可已添加');
  } catch { /* Request errors are shown centrally. */ }
  finally { saving.value = false; }
}
async function renew() {
  if (!renewal.value || saving.value) return;
  saving.value = true;
  try {
    await requestClient.post('/permits/' + renewal.value.id + '/renew', formData({ photo: photo.value }));
    renewal.value = undefined;
    detail.value = undefined;
    await load();
    message.success('作业许可已续期');
  } catch { /* Request errors are shown centrally. */ }
  finally { saving.value = false; }
}
async function history(row: Permit) {
  try {
    renewHistory.value = await requestClient.get<typeof renewHistory.value>('/permits/' + row.id + '/renewals');
    renewalOpen.value = true;
  } catch { /* Request errors are shown centrally. */ }
}
function remove(row: Permit) {
  Modal.confirm({ title: '删除这张作业票？', okType: 'danger',
    onOk: async () => { await requestClient.delete('/permits/' + row.id); detail.value = undefined; await load(); } });
}
async function replacePhoto(row: Permit, file: File) {
  if (saving.value) return;
  saving.value = true;
  try {
    detail.value = await requestClient.post<Permit>('/permits/' + row.id + '/photo', formData({ photo: file }));
    await load();
  } catch { /* Request errors are shown centrally. */ }
  finally { saving.value = false; }
}
</script>

<template>
  <Page title="作业许可">
    <Card>
      <template #extra><Space><Button :loading="loading" @click="load">刷新</Button><Button type="primary" @click="create">新增许可</Button></Space></template>
      <div class="mb-4 flex flex-wrap gap-3">
        <Input v-model:value="search" aria-label="搜索许可" allow-clear class="max-w-[22rem]" placeholder="搜索区域、作业票或负责人" />
        <Select v-model:value="filter" aria-label="许可状态" class="w-36" :options="[{ value: '', label: '全部状态' }, ...Object.entries(states).map(([value, label]) => ({ value, label }))]" />
      </div>
      <Alert v-if="failed" class="mb-4" message="作业许可列表加载失败" type="error" />
      <ResponsiveTable :columns="columns" :data-source="list" row-key="id" :loading="loading" :scroll="{ x: 700 }">
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'type'">{{ permitLabels[record.type] || record.type }}</template>
          <template v-if="column.key === 'area'">{{ record.area?.name || '—' }}</template>
          <template v-if="column.key === 'end'">{{ dateTime(record.end_time) }}</template>
          <Tag v-if="column.key === 'status'" :color="status(record as Permit) === 'active' ? 'green' : status(record as Permit) === 'expired' ? 'red' : 'orange'">{{ states[status(record as Permit)] }}</Tag>
          <Button v-if="column.key === 'action'" type="link" @click="detail = record as Permit">详情</Button>
        </template>
      </ResponsiveTable>
    </Card>
    <Modal :open="Boolean(detail)" :title="detail ? permitLabels[detail.type] : '作业票详情'" :footer="null" @cancel="detail = undefined">
      <div v-if="detail" class="grid gap-3">
        <p>{{ detail.area?.name }} · 负责人 {{ detail.responsible_person }}</p>
        <p class="text-muted-foreground">截止 {{ dateTime(detail.end_time) }} · 上传人 {{ detail.applicant?.real_name || '—' }}</p>
        <p class="break-words whitespace-pre-wrap">{{ detail.description }}</p>
        <PhotoEvidence :value="detail.photo_url" alt="作业票据" />
        <Space wrap>
          <Button @click="history(detail)">续期记录</Button>
          <Button v-if="owns(detail)" @click="renewal = detail; photo = undefined">续期</Button>
          <PhotoCapture v-if="owns(detail)" label="更新照片" :loading="saving" @photo="(file) => detail && replacePhoto(detail, file)" />
          <Button v-if="owns(detail)" danger @click="remove(detail)">删除</Button>
        </Space>
      </div>
    </Modal>
    <Modal v-model:open="open" title="新增作业许可" :footer="null">
      <Form :model="form" layout="vertical" @finish="save">
        <FormItem name="area_id" label="所属区域" :rules="[{ required: true }]"><Select v-model:value="form.area_id" :options="areaOptions(areas.rows.value)" /></FormItem>
        <FormItem name="type" label="票证类型与级别" :rules="[{ required: true }]"><Select v-model:value="form.type" :options="options" /></FormItem>
        <FormItem name="responsible_person" label="负责人" :rules="[{ required: true, whitespace: true }]"><Input v-model:value="form.responsible_person" :maxlength="50" /></FormItem>
        <FormItem label="作业描述"><Input.TextArea v-model:value="form.description" :rows="3" /></FormItem>
        <Space wrap><PhotoCapture label="拍摄票据" @photo="(file) => photo = file" /><Tag v-if="photo" color="green">已选照片</Tag>
          <Button type="primary" html-type="submit" :loading="saving">保存</Button></Space>
      </Form>
    </Modal>
    <Modal :open="Boolean(renewal)" title="续期作业许可" :confirm-loading="saving" @ok="renew" @cancel="renewal = undefined">
      <p class="mb-3">新有效期按该票种规则计算。</p>
      <Space><PhotoCapture label="更新票证照片" @photo="(file) => photo = file" /><Tag v-if="photo" color="green">已选照片</Tag></Space>
    </Modal>
    <Modal v-model:open="renewalOpen" title="续期记录" :footer="null">
      <p v-if="!renewHistory.length">暂无续期记录</p>
      <ul v-else class="grid gap-3"><li v-for="record in renewHistory" :key="record.id">
        <p>{{ dateTime(record.created_at) }}</p><p>{{ dateTime(record.old_end_time) }} → {{ dateTime(record.new_end_time) }}</p>
        <PhotoEvidence :value="record.new_photo_url" alt="续期票据" /></li></ul>
    </Modal>
  </Page>
</template>
