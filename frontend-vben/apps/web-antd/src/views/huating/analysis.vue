<script lang="ts" setup>
import type { Area, CheckItem, Person, RequiredPermit } from '#/api/fieldwork';
import { computed, nextTick, ref, watch } from 'vue';
import { Page } from '@vben/common-ui';
import { Button, Card, Checkbox, Empty, Input, Modal, Select, Space, Tag, message } from 'ant-design-vue';
import { Send, Trash2 } from '@vben/icons';
import { areaOptions, dateTime, getAreas, permitLabels } from '#/api/fieldwork';
import { requestClient } from '#/api/request';
import { useFieldAnalysis } from '#/store/fieldAnalysis';

interface Result {
  type?: string; summary?: string; content?: string; items?: CheckItem[]; permits?: RequiredPermit[];
}
interface History {
  id: number; title: string; area_id?: number; session_id: string; item_count: number; created_at: string; payload: Result;
}
interface Provider { id: string; name: string; model: string; enabled: boolean }

const props = defineProps<{ mode: 'safety' | 'quality' }>();
const store = useFieldAnalysis();
const state = computed(() => store.modes[props.mode]);
const quality = computed(() => props.mode === 'quality');
const api = computed(() => quality.value ? '/quality' : '/ai');
const areas = ref<Area[]>([]);
const providers = ref<Provider[]>([]);
const assignees = ref<Person[]>([]);
const histories = ref<History[]>([]);
const assignee = ref<number>();
const picked = ref<number[]>([]);
const pickedPermits = ref<number[]>([]);
const input = ref('');
const historyLimit = ref(6);
const loadingHistory = ref(false);
const chatLog = ref<HTMLElement>();
const currentArea = computed(() => areas.value.find((area) => area.id === state.value.areaId));
const projectName = computed(() => areas.value.find((area) => area.id === currentArea.value?.parent_id)?.name || currentArea.value?.name || '');
const available = computed(() => state.value.draft?.items.flatMap((_, index) => state.value.draft?.sentItems[index] ? [] : [index]) || []);
const locked = computed(() => Boolean(Object.keys(state.value.draft?.sentItems || {}).length));
watch(() => state.value.messages.length, async () => {
  await nextTick();
  if (chatLog.value) chatLog.value.scrollTop = chatLog.value.scrollHeight;
});

const indexes = (length: number) => Array.from({ length }, (_, index) => index);
function setDraft(result: Result, sessionId: string, title?: string) {
  state.value.draft = { title: result.summary || title || '现场检查任务', sessionId, items: result.items || [],
    permits: quality.value ? [] : result.permits || [], sentItems: {}, sentPermits: {} };
  picked.value = indexes(state.value.draft.items.length);
  pickedPermits.value = state.value.draft.permits.flatMap((permit, index) => permit.covered_by_existing_permit ? [] : [index]);
}
function reset() {
  const areaId = state.value.areaId;
  const providerId = state.value.providerId;
  store.reset(props.mode);
  state.value.areaId = areaId;
  state.value.providerId = providerId;
  input.value = '';
  picked.value = [];
  pickedPermits.value = [];
}
async function refreshHistory(signal?: AbortSignal) {
  const endpoint = api.value;
  const area_id = state.value.areaId;
  loadingHistory.value = true;
  try {
    const records = await requestClient.get<History[]>(endpoint + '/history',
      { signal, params: { area_id, limit: 200, include_payload: !quality.value } });
    if (!signal?.aborted && endpoint === api.value && area_id === state.value.areaId) histories.value = records;
  } catch { /* Request errors are shown centrally. */ }
  finally { if (!signal?.aborted) loadingHistory.value = false; }
}
watch(() => props.mode, async (_mode, _old, cleanup) => {
  let active = true;
  cleanup(() => { active = false; });
  input.value = '';
  histories.value = [];
  assignee.value = undefined;
  picked.value = state.value.draft && !locked.value ? indexes(state.value.draft.items.length) : [];
  pickedPermits.value = state.value.draft && !locked.value ? state.value.draft.permits.flatMap((permit, index) => permit.covered_by_existing_permit ? [] : [index]) : [];
  try {
    const [options, config] = await Promise.all([getAreas(), requestClient.get<{ providers: Provider[]; active_provider_id?: string }>('/ai/runtime-config')]);
    if (!active) return;
    areas.value = options;
    providers.value = (config.providers || []).filter((provider) => provider.enabled !== false);
    state.value.areaId ??= options[0]?.id;
    state.value.providerId ??= config.active_provider_id || providers.value[0]?.id;
  } catch { /* Request errors are shown centrally. */ }
}, { immediate: true });

watch([() => state.value.areaId, () => props.mode], async ([areaId, kind], _old, cleanup) => {
  const controller = new AbortController();
  cleanup(() => controller.abort());
  historyLimit.value = 6;
  histories.value = [];
  assignees.value = [];
  assignee.value = undefined;
  await Promise.all([refreshHistory(controller.signal), (async () => {
    if (!areaId) return;
    try {
      const people = await requestClient.get<Person[]>('/tasks/assignees', { signal: controller.signal, params: { area_id: areaId, kind } });
      if (!controller.signal.aborted) assignees.value = people;
    } catch { /* Request errors are shown centrally. */ }
  })()]);
}, { immediate: true });

function parse(content: string): Result {
  const cleaned = content.replace(/<think>[\s\S]*?<\/think>/gi, '').split('</think>').at(-1)?.trim() || '';
  for (const text of [cleaned, cleaned.slice(cleaned.indexOf('{'), cleaned.lastIndexOf('}') + 1)]) {
    try {
      const parsed = JSON.parse(text);
      if (parsed && typeof parsed === 'object') return parsed;
    } catch { /* Plain text is a valid answer. */ }
  }
  return { content: cleaned };
}
async function send() {
  const text = input.value.trim();
  const current = state.value;
  if (!text || current.busy || current.sending) return;
  current.busy = true;
  input.value = '';
  current.messages.push({ role: 'user', content: text });
  try {
    const context = [projectName.value, currentArea.value?.name, current.workPoint, current.processName].filter(Boolean).join(' / ');
    const data = await requestClient.post<{ session_id: string; content: string }>(api.value + '/chat', {
      session_id: current.sessionId, provider_id: current.providerId, area_id: current.areaId,
      message: context ? context + '\n' + text : text,
    }, { timeout: 180_000 });
    current.sessionId = data.session_id;
    const result = parse(data.content);
    if (result.type === 'checklist' && result.items?.length) {
      if (state.value === current) {
        setDraft(result, data.session_id);
        void refreshHistory();
      } else {
        current.draft = { title: result.summary || '现场检查任务', sessionId: data.session_id,
          items: result.items, permits: result.permits || [], sentItems: {}, sentPermits: {} };
      }
      current.messages.push({ role: 'assistant', content: '已生成 ' + result.items.length + ' 条检查项。' });
    } else {
      current.messages.push({ role: 'assistant', content: result.content || '请补充现场情况。' });
    }
  } catch {
    if (state.value === current) input.value = text;
  } finally { current.busy = false; }
}
async function loadHistory(record: History) {
  if (state.value.busy || state.value.sending) return;
  const current = state.value;
  current.busy = true;
  try {
    const full = record.payload?.items ? record : await requestClient.get<History>(api.value + '/history/' + record.id);
    if (state.value !== current) return;
    if (!full.payload.items?.length) { message.warning('该记录没有可下发的检查项'); return; }
    if (full.area_id) current.areaId = full.area_id;
    current.sessionId = full.session_id;
    setDraft(full.payload, full.session_id, full.title);
  } catch { /* Request errors are shown centrally. */ }
  finally { current.busy = false; }
}
function remove(record: History) {
  const endpoint = api.value;
  Modal.confirm({ title: '删除这条分析历史？', okType: 'danger',
    onOk: async () => { await requestClient.delete(endpoint + '/history/' + record.id); if (endpoint === api.value) await refreshHistory(); } });
}
async function dispatch() {
  const current = state.value;
  const draft = current.draft;
  const user = assignees.value.find((person) => person.id === assignee.value);
  const itemIndexes = picked.value.filter((index) => draft?.items[index] && !draft.sentItems[index]);
  if (!draft || !user || !current.areaId || !itemIndexes.length || current.sending || current.busy) return;
  current.sending = true;
  const permitIndexes = pickedPermits.value.filter((index) => draft.permits[index] && !draft.sentPermits[index]);
  try {
    const result = await requestClient.post<{ task_id: number }>(api.value + '/create-task', {
      session_id: draft.sessionId, area_id: current.areaId, assignee_id: user.id, title: draft.title,
      project_name: projectName.value, work_point: current.workPoint.trim(), process_name: current.processName.trim(),
      items: itemIndexes.map((index) => draft.items[index]),
      permits: permitIndexes.map((index) => {
        const permit = draft.permits[index]!;
        return { ...permit, description: [projectName.value, currentArea.value?.name, current.workPoint, current.processName,
          draft.title, permitLabels[permit.type] || permit.type].filter(Boolean).filter((part, i, all) => all.indexOf(part) === i).join(' ') };
      }),
    }, { timeout: 180_000 });
    if (!result.task_id) throw new Error('No task ID');
    const name = user.real_name || user.username;
    itemIndexes.forEach((index) => draft.sentItems[index] = name);
    permitIndexes.forEach((index) => draft.sentPermits[index] = name);
    if (state.value === current) {
      picked.value = [];
      pickedPermits.value = [];
      assignee.value = undefined;
    }
    message.success('已下发给 ' + name + '，共 ' + itemIndexes.length + ' 项');
  } catch { /* Keep selections after failed delivery. */ }
  finally { current.sending = false; }
}
</script>

<template>
  <Page :title="quality ? '质量控制' : '安全控制'">
    <div class="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <div class="grid min-w-0 gap-4">
        <Card title="对话分析区">
          <template #extra><Button size="small" :disabled="state.busy || state.sending" @click="reset">清空对话</Button></template>
          <div ref="chatLog" role="log" tabindex="0" aria-label="分析对话" class="bg-accent mb-3 grid min-h-[7.5rem] max-h-[42dvh] gap-2 overflow-auto rounded-md p-3">
            <Empty v-if="!state.messages.length" :image="Empty.PRESENTED_IMAGE_SIMPLE" description="暂无对话" class="my-1!" />
            <p v-for="(entry, index) in state.messages" :key="index" class="max-w-[94%] self-start break-words whitespace-pre-wrap rounded-md border p-2"
               :class="entry.role === 'user' ? 'border-primary/20 bg-primary/10 justify-self-end' : 'bg-card'">{{ entry.content }}</p>
            <p v-if="state.busy" class="text-muted-foreground" role="status">正在处理…</p>
          </div>
          <form class="flex items-end gap-2" @submit.prevent="send">
            <Input.TextArea v-model:value="input" aria-label="作业描述" placeholder="描述作业场景" :auto-size="{ minRows: 1, maxRows: 6 }" />
            <Button type="primary" html-type="submit" :loading="state.busy" :disabled="!input.trim() || state.sending"><Send :size="15" /> 发送</Button>
          </form>
        </Card>
        <Card title="分析历史">
          <template #extra><Button size="small" :loading="loadingHistory" @click="refreshHistory()">刷新</Button></template>
          <Empty v-if="!histories.length" :image="Empty.PRESENTED_IMAGE_SIMPLE" description="暂无分析历史" />
          <ul v-else class="divide-border divide-y">
            <li v-for="record in histories.slice(0, historyLimit)" :key="record.id" class="flex flex-wrap items-center justify-between gap-2 py-3">
              <div class="min-w-0 grow">
                <strong class="break-words">{{ record.title }}</strong>
                <p class="text-muted-foreground text-xs">{{ dateTime(record.created_at) }} · {{ record.item_count }} 项</p>
              </div>
              <Space>
                <Button size="small" :disabled="state.busy || state.sending" @click="loadHistory(record)">载入下发</Button>
                <Button size="small" danger aria-label="删除分析历史" @click="remove(record)"><Trash2 :size="14" /></Button>
              </Space>
            </li>
          </ul>
          <Button v-if="historyLimit < histories.length" class="mt-3" block @click="historyLimit += 6">更多</Button>
        </Card>
      </div>
      <Card :title="quality ? '质量任务草稿' : '安全任务草稿'" class="min-w-0">
        <div class="grid gap-2 sm:grid-cols-2">
          <label class="grid gap-1">所属区域<Select v-model:value="state.areaId" :options="areaOptions(areas)" :disabled="locked || state.busy || state.sending" /></label>
          <label class="grid gap-1">分析模型<Select v-model:value="state.providerId" :options="providers.map((p) => ({ value: p.id, label: p.name || p.model }))" /></label>
          <label class="grid gap-1">作业点<Input v-model:value="state.workPoint" :readonly="locked" :maxlength="200" /></label>
          <label class="grid gap-1">施工工序<Input v-model:value="state.processName" :readonly="locked" :maxlength="200" /></label>
        </div>
        <Empty v-if="!state.draft" class="mt-4" description="暂无任务草稿" />
        <template v-else>
          <h2 class="my-4 break-words text-base font-semibold">{{ state.draft.title }}</h2>
          <label class="mb-3 grid gap-1">本批执行人
            <Select v-model:value="assignee" :disabled="state.sending" placeholder="选择执行人"
              :options="assignees.map((p) => ({ value: p.id, label: p.real_name || p.username }))" />
          </label>
          <section v-if="state.draft.permits.length" class="mb-3 grid gap-2">
            <h3 class="font-semibold">作业票要求</h3>
            <Checkbox.Group v-model:value="pickedPermits" class="grid! gap-2">
              <div v-for="(permit, index) in state.draft.permits" :key="index" class="border-border rounded-md border p-2">
                <div class="flex flex-wrap items-start justify-between gap-2">
                  <Checkbox :value="index" :disabled="state.sending || Boolean(state.draft.sentPermits[index])">{{ permitLabels[permit.type] || permit.type }}</Checkbox>
                  <Tag v-if="state.draft.sentPermits[index]" color="green">已指派 {{ state.draft.sentPermits[index] }}</Tag>
                  <Tag v-else-if="permit.covered_by_existing_permit" color="blue">许可池已有 · 剩 {{ permit.existing_permit_match?.remaining_percent ?? '—' }}%</Tag>
                </div>
                <p class="text-muted-foreground mt-1 break-words text-xs">{{ permit.reason || permit.description }}</p>
              </div>
            </Checkbox.Group>
          </section>
          <div class="mb-2 flex flex-wrap items-center justify-between gap-2">
            <h3 class="font-semibold">检查项</h3>
            <Space><Button size="small" :disabled="state.sending" @click="picked = available">全选待下发</Button>
              <Button size="small" :disabled="state.sending" @click="picked = []">清空勾选</Button></Space>
          </div>
          <Checkbox.Group v-model:value="picked" class="grid! min-w-0 gap-2 md:max-h-[48dvh] md:overflow-auto">
            <div v-for="(item, index) in state.draft.items" :key="index" class="border-border min-w-0 rounded-md border p-2 [overflow-wrap:anywhere]">
              <div class="flex flex-wrap justify-between gap-2">
                <Checkbox :value="index" class="min-w-0 max-w-full" :disabled="state.sending || Boolean(state.draft.sentItems[index])"><strong class="whitespace-pre-wrap">{{ index + 1 }}. {{ item.risk_description }}</strong></Checkbox>
                <Tag v-if="state.draft.sentItems[index]" color="green">已指派 {{ state.draft.sentItems[index] }}</Tag>
              </div>
              <p v-if="item.inspection_points" class="text-muted-foreground mt-1 text-xs whitespace-pre-wrap">{{ item.inspection_points }}</p>
              <p v-if="item.photo_requirements" class="text-muted-foreground mt-1 text-xs whitespace-pre-wrap">{{ item.photo_requirements }}</p>
            </div>
          </Checkbox.Group>
          <Button class="mt-4" block type="primary" :loading="state.sending" :disabled="!assignee || !picked.length || state.busy" @click="dispatch">
            下发所选（{{ picked.length }} 项）
          </Button>
        </template>
      </Card>
    </div>
  </Page>
</template>
