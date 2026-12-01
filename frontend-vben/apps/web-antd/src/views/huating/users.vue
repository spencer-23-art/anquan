<script lang="ts" setup>
import type { Person } from '#/api/fieldwork';
import { computed, reactive, ref } from 'vue';
import { Page } from '@vben/common-ui';
import { useUserStore } from '@vben/stores';
import { Alert, Button, Card, Form, FormItem, Input, Modal, Select, Space, Tag, message } from 'ant-design-vue';
import ResponsiveTable from './ResponsiveTable.vue';
import { areaOptions, getAreas, getUsers, roleLabels } from '#/api/fieldwork';
import { requestClient } from '#/api/request';
import { useRecords } from './useRecords';

const users = useUserStore();
const { rows, loading, failed, load } = useRecords(getUsers);
const areas = useRecords(() => getAreas(true));
const search = ref('');
const filter = ref('pending');
const editing = ref<Person>();
const saving = ref(false);
const model = reactive<{ role: string; status: string; managed_area_id?: number }>({ role: 'inspector', status: 'pending' });
const states: Record<string, string> = { pending: '待审核', approved: '已启用', rejected: '已驳回', suspended: '已停用' };
const statusOptions = Object.entries(states).map(([value, label]) => ({ value, label }));
const roles = Object.entries(roleLabels).map(([value, label]) => ({ value, label }));
const list = computed(() => rows.value.filter((row) =>
  (!filter.value || row.status === filter.value) && (row.real_name + ' ' + row.username).includes(search.value.trim()),
));
const columns = [
  { title: '姓名', dataIndex: 'real_name' }, { title: '用户名', dataIndex: 'username' },
  { title: '岗位', key: 'role' }, { title: '所属区域', key: 'area' },
  { title: '状态', key: 'status' }, { title: '操作', key: 'action', width: 156 },
];
function edit(person: Person) {
  editing.value = person;
  Object.assign(model, { role: person.role, status: person.status, managed_area_id: person.managed_area_id || undefined });
}
async function save() {
  if (!editing.value || saving.value) return;
  saving.value = true;
  try {
    await requestClient.put('/users/' + editing.value.id + '/permissions', { ...model, managed_area_id: model.managed_area_id ?? null });
    editing.value = undefined;
    message.success('授权已保存');
    await load();
  } catch { /* Error is shown by the request client. */ }
  finally { saving.value = false; }
}
function remove(person: Person) {
  Modal.confirm({ title: '删除账号 ' + person.username + '？', okType: 'danger',
    autoFocusButton: 'cancel', cancelText: '取消', okText: '删除',
    onOk: async () => { await requestClient.delete('/users/' + person.id); await load(); } });
}
function suspend(person: Person) {
  Modal.confirm({
    title: '停用账号 ' + person.username + '？',
    content: '停用后不能登录或接收新任务，已有任务和历史记录会保留。',
    autoFocusButton: 'cancel',
    cancelText: '取消',
    okText: '停用',
    okType: 'danger',
    onOk: async () => {
      await requestClient.put('/users/' + person.id + '/suspend');
      message.success('账号已停用');
      await load();
    },
  });
}
</script>

<template>
  <Page title="用户与授权">
    <Card>
      <template #extra><Button :loading="loading" @click="load">刷新</Button></template>
      <div class="mb-4 flex flex-wrap gap-3">
        <Input v-model:value="search" allow-clear class="max-w-[18rem]" aria-label="搜索人员" placeholder="搜索姓名或账号" />
        <Select v-model:value="filter" class="w-36" aria-label="审核状态" :options="[{ value: '', label: '全部状态' }, ...statusOptions]" />
      </div>
      <Alert v-if="failed" class="mb-4" message="用户列表加载失败" type="error" />
      <ResponsiveTable :columns="columns" :data-source="list" :loading="loading" row-key="id" :scroll="{ x: 720 }" size="middle">
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'role'">{{ roleLabels[record.role] }}</template>
          <template v-if="column.key === 'area'">{{ areas.rows.value.find((item) => item.id === record.managed_area_id)?.name || '—' }}</template>
          <Tag v-if="column.key === 'status'" :color="record.status === 'approved' ? 'green' : 'orange'">{{ states[record.status] }}</Tag>
          <Space v-if="column.key === 'action' && String(record.id) !== users.userInfo?.userId">
            <Button size="small" type="link" @click="edit(record as Person)">授权</Button>
            <Button v-if="record.status === 'approved'" size="small" danger type="link" @click="suspend(record as Person)">停用</Button>
            <Button v-else size="small" danger type="link" @click="remove(record as Person)">删除</Button>
          </Space>
        </template>
      </ResponsiveTable>
    </Card>
    <Modal :open="Boolean(editing)" :title="'账号授权 · ' + (editing?.real_name || '')" :footer="null" @cancel="editing = undefined">
      <Form :model="model" layout="vertical" @finish="save">
        <FormItem name="role" label="岗位"><Select v-model:value="model.role" :options="roles" /></FormItem>
        <FormItem name="managed_area_id" label="所属区域"><Select v-model:value="model.managed_area_id" :options="areaOptions(areas.rows.value)" allow-clear /></FormItem>
        <FormItem name="status" label="账号状态"><Select v-model:value="model.status" :options="statusOptions" /></FormItem>
        <Button type="primary" html-type="submit" :loading="saving">保存授权</Button>
      </Form>
    </Modal>
  </Page>
</template>
