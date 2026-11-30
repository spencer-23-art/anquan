<script lang="ts" setup>
import type { Area } from '#/api/fieldwork';
import { computed, reactive, ref } from 'vue';
import { Page } from '@vben/common-ui';
import { Alert, Button, Card, Form, FormItem, Input, Modal, Select, Space, Tag, Tooltip, message } from 'ant-design-vue';
import ResponsiveTable from './ResponsiveTable.vue';
import { Plus, RefreshCw, SquarePen } from '@vben/icons';
import { areaOptions, getAreas } from '#/api/fieldwork';
import { requestClient } from '#/api/request';
import { useRecords } from './useRecords';
const { rows, loading, failed, load } = useRecords(() => getAreas(true));
const search = ref('');
const open = ref(false);
const saving = ref(false);
const id = ref<number>();
const model = reactive<{ name: string; parent_id?: number; description: string }>({ name: '', description: '' });
const parents = computed(() => areaOptions(rows.value.filter((row) => !row.parent_id && row.id !== id.value)));
const list = computed(() => rows.value.filter((row) => row.name.includes(search.value.trim())));
const columns = [
  { title: '名称', dataIndex: 'name' }, { title: '上级项目', key: 'parent' },
  { title: '状态', key: 'status' }, { title: '说明', dataIndex: 'description' }, { title: '操作', key: 'action', width: 176 },
];
function edit(row?: Area) {
  id.value = row?.id;
  Object.assign(model, { name: row?.name || '', parent_id: row?.parent_id || undefined, description: row?.description || '' });
  open.value = true;
}
async function save() {
  saving.value = true;
  try {
    const data = { ...model, name: model.name.trim(), parent_id: model.parent_id ?? null };
    if (id.value) await requestClient.put('/areas/' + id.value, data);
    else await requestClient.post('/areas', data);
    message.success('区域已保存');
    open.value = false;
    await load();
  } catch { /* Error is shown by the request client. */ }
  finally { saving.value = false; }
}
function changeArchive(row: Area) {
  Modal.confirm({
    title: (row.is_active ? '归档 ' : '恢复 ') + row.name + '？',
    onOk: async () => { await requestClient.post('/areas/' + row.id + (row.is_active ? '/archive' : '/restore')); await load(); },
  });
}
</script>

<template>
  <Page title="项目与区域">
    <Card>
      <template #extra>
        <Space>
          <Tooltip title="刷新"><Button aria-label="刷新区域" :loading="loading" @click="load"><RefreshCw :size="15" /></Button></Tooltip>
          <Button type="primary" @click="edit()"><Plus :size="15" /> 新增项目或区域</Button>
        </Space>
      </template>
      <Input v-model:value="search" allow-clear class="mb-4 max-w-[20rem]" aria-label="搜索项目或区域" placeholder="搜索项目或区域" />
      <Alert v-if="failed" class="mb-4" message="区域加载失败，请刷新重试" type="error" />
      <ResponsiveTable :columns="columns" :data-source="list" :loading="loading" row-key="id" :scroll="{ x: 640 }" size="middle">
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'parent'">{{ rows.find((item) => item.id === record.parent_id)?.name || '—' }}</template>
          <Tag v-if="column.key === 'status'" :color="record.is_active ? 'green' : 'default'">{{ record.is_active ? '使用中' : '已归档' }}</Tag>
          <Space v-if="column.key === 'action'">
            <Tooltip title="编辑"><Button :aria-label="'编辑' + record.name" size="small" @click="edit(record as Area)"><SquarePen :size="14" /></Button></Tooltip>
            <Button size="small" @click="changeArchive(record as Area)">{{ record.is_active ? '归档' : '恢复' }}</Button>
          </Space>
        </template>
      </ResponsiveTable>
    </Card>
    <Modal v-model:open="open" :title="id ? '编辑项目或区域' : '新增项目或区域'" :footer="null">
      <Form :model="model" layout="vertical" @finish="save">
        <FormItem name="name" label="名称" :rules="[{ required: true, whitespace: true }]"><Input v-model:value="model.name" :maxlength="100" /></FormItem>
        <FormItem name="parent_id" label="上级项目"><Select v-model:value="model.parent_id" :options="parents" allow-clear placeholder="选择上级项目" /></FormItem>
        <FormItem name="description" label="说明"><Input.TextArea v-model:value="model.description" :rows="3" /></FormItem>
        <Button type="primary" html-type="submit" :loading="saving">保存</Button>
      </Form>
    </Modal>
  </Page>
</template>
