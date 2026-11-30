<script lang="ts" setup>
import type { Area } from '#/api/fieldwork';
import { computed, reactive, ref, watch } from 'vue';
import { Page } from '@vben/common-ui';
import { Alert, Button, Card, Form, FormItem, Input, InputNumber, Select, Space, Tag, message } from 'ant-design-vue';
import ResponsiveTable from './ResponsiveTable.vue';
import { areaOptions, dateTime, download, formData, getAreas, today } from '#/api/fieldwork';
import { requestClient } from '#/api/request';
import PhotoCapture from './PhotoCapture.vue';
import { useRecords } from './useRecords';

interface Rule { id: string; label: string; rule_reference: string; legal_basis: string; technical_basis: string; source_url?: string }
interface Fine { id: number; number: string; ticket_type: string; project_name: string; amount: string; creator_name?: string; created_at: string }

const areas = useRecords(getAreas);
const { rows, loading, failed, load } = useRecords(() => requestClient.get<Fine[]>('/fines/history'));
const form = reactive({
  penalty_type: 'safety', area_id: undefined as number | undefined,
  team_name: '', location: '', discovery_date: today(), amount: undefined as number | undefined,
  input: '', rule_id: undefined as string | undefined, description: '',
});
const photos = ref<File[]>([]);
const rules = ref<Rule[]>([]);
const busy = ref<'description' | 'rules' | 'save'>();
const search = ref('');
const filtered = computed(() => rows.value.filter((item) =>
  [item.number, item.project_name, item.creator_name].join(' ').includes(search.value.trim())));
const project = computed(() => {
  const area = areas.rows.value.find((item) => item.id === form.area_id);
  return areas.rows.value.find((item) => item.id === area?.parent_id)?.name || area?.name || '';
});
const rule = computed(() => rules.value.find((item) => item.id === form.rule_id));
const columns = [
  { title: '编号', dataIndex: 'number' }, { title: '类型', key: 'type' },
  { title: '项目名称', dataIndex: 'project_name' }, { title: '金额', key: 'amount' },
  { title: '开具人', dataIndex: 'creator_name' }, { title: '时间', key: 'created' }, { title: '下载', key: 'download' },
];
watch(() => [form.penalty_type, form.area_id, form.team_name, form.location, form.input], () => {
  form.rule_id = undefined;
  rules.value = [];
});
const projects = computed(() => {
  const all: Area[] = areas.rows.value;
  return areaOptions(all);
});
function details() {
  return { ...form, project_name: project.value };
}
async function loadRules() {
  if (busy.value) return;
  busy.value = 'rules';
  try {
    const data = await requestClient.get<{ options: Rule[]; recommended_rule_id?: string }>('/fines/rule-options', {
      params: { type: form.penalty_type, input: form.input, project_name: project.value, team_name: form.team_name, location: form.location },
    });
    rules.value = data.options;
    if (!rules.value.length) message.info('未找到匹配条款');
  } catch { /* Request errors are shown centrally. */ }
  finally { busy.value = undefined; }
}
async function generateDescription() {
  if (!form.rule_id || busy.value) return;
  busy.value = 'description';
  try {
    const result = await requestClient.post<{ description: string }>('/fines/generate-description', details(), { timeout: 180_000 });
    form.description = result.description;
  } catch { /* Request errors are shown centrally. */ }
  finally { busy.value = undefined; }
}
async function downloadFine(id: number, filename: string) {
  try {
    const data = await requestClient.get<Blob>('/fines/' + id + '/download', { responseType: 'blob' });
    download(data, filename);
  } catch { /* Request errors are shown centrally. */ }
}
async function save() {
  if (busy.value) return;
  busy.value = 'save';
  try {
    const { input: _input, ...values } = details();
    const body = formData(values);
    photos.value.forEach((photo) => body.append('photos', photo));
    const result = await requestClient.post<{ id: number; number: string; filename: string }>('/fines', body, { timeout: 90_000 });
    message.success('罚单已开具 · ' + result.number);
    photos.value = [];
    form.description = '';
    await load();
    await downloadFine(result.id, result.filename);
  } catch { /* Request errors are shown centrally. */ }
  finally { busy.value = undefined; }
}
</script>

<template>
  <Page title="在线罚单">
    <div class="grid gap-4">
      <Card title="开具罚单">
        <Form layout="vertical" :model="form" :disabled="Boolean(busy)" @finish="save">
          <div class="grid gap-x-4 md:grid-cols-3">
            <FormItem label="罚单类型" name="penalty_type"><Select v-model:value="form.penalty_type" :options="[{ value: 'safety', label: '安全罚单' }, { value: 'quality', label: '质量罚单' }]" /></FormItem>
            <FormItem label="项目名称" name="area_id" :rules="[{ required: true }]"><Select v-model:value="form.area_id" :options="projects" show-search option-filter-prop="label" /></FormItem>
            <FormItem label="受罚班组 / 责任人" name="team_name" :rules="[{ required: true, whitespace: true }]"><Input v-model:value="form.team_name" /></FormItem>
            <FormItem label="违规部位" name="location" :rules="[{ required: true, whitespace: true }]"><Input v-model:value="form.location" /></FormItem>
            <FormItem label="发现日期" name="discovery_date"><input v-model="form.discovery_date" type="date" class="border-input bg-background h-8 w-full rounded-md border px-2" :max="today()" /></FormItem>
            <FormItem label="罚款金额（元）" name="amount" :rules="[{ required: true, type: 'number', min: 0.01 }]"><InputNumber v-model:value="form.amount" class="w-full!" :min="0.01" :precision="2" /></FormItem>
          </div>
          <FormItem label="违规概况" name="input"><Input.TextArea v-model:value="form.input" :auto-size="{ minRows: 2, maxRows: 5 }" /></FormItem>
          <div class="grid items-end gap-3 md:grid-cols-[minmax(0,1fr)_auto]">
            <FormItem label="确认依据条款" name="rule_id" :rules="[{ required: true }]" class="mb-0!">
              <Select v-model:value="form.rule_id" :options="rules.map((item) => ({ value: item.id, label: item.label }))" />
            </FormItem>
            <Button :loading="busy === 'rules'" @click="loadRules">查找条款</Button>
          </div>
          <Alert v-if="rule" class="mt-3" :message="rule.rule_reference" :description="[rule.legal_basis, rule.technical_basis].filter(Boolean).join(' / ')" type="info" />
          <FormItem class="mt-4" label="正式描述" name="description" :rules="[{ required: true, whitespace: true }]">
            <Input.TextArea v-model:value="form.description" :auto-size="{ minRows: 4, maxRows: 10 }" />
          </FormItem>
          <Space wrap>
            <Button :disabled="!form.rule_id || !form.input.trim()" :loading="busy === 'description'" @click="generateDescription">AI 生成描述</Button>
            <PhotoCapture label="拍摄证据" @photo="(photo) => photos.push(photo)" />
            <Tag v-for="(_, index) in photos" :key="index" closable @close="photos.splice(index, 1)">照片 {{ index + 1 }}</Tag>
            <Button type="primary" html-type="submit" :loading="busy === 'save'">开具并下载</Button>
          </Space>
        </Form>
      </Card>
      <Card title="罚单历史">
        <template #extra><Button :loading="loading" @click="load">刷新</Button></template>
        <Input v-model:value="search" aria-label="搜索罚单" class="mb-4 max-w-[22rem]" allow-clear placeholder="搜索编号、项目或开具人" />
        <Alert v-if="failed" type="error" message="罚单历史加载失败" />
        <ResponsiveTable :columns="columns" :data-source="filtered" :loading="loading" :scroll="{ x: 820 }" row-key="id">
          <template #bodyCell="{ column, record }">
            <Tag v-if="column.key === 'type'" :color="record.ticket_type === 'safety' ? 'orange' : 'cyan'">{{ record.ticket_type === 'safety' ? '安全' : '质量' }}</Tag>
            <template v-if="column.key === 'amount'">¥{{ record.amount }}</template>
            <template v-if="column.key === 'created'">{{ dateTime(record.created_at) }}</template>
            <Button v-if="column.key === 'download'" type="link" @click="downloadFine(record.id, record.number + '.pdf')">下载 PDF</Button>
          </template>
        </ResponsiveTable>
      </Card>
    </div>
  </Page>
</template>
