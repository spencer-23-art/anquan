<script lang="ts" setup>
import type { CheckItem, RequiredPermit, Task } from '#/api/fieldwork';
import { computed, nextTick, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { Page } from '@vben/common-ui';
import { ArrowLeft, MessageSquareCode, RotateCw } from '@vben/icons';
import { usePreferences } from '@vben/preferences';
import { useUserStore } from '@vben/stores';
import { Alert, Button, Card, Empty, Input, Modal, Progress, Select, Space, Tag, message } from 'ant-design-vue';
import ResponsiveTable from './ResponsiveTable.vue';
import { dateTime, formData, getTaskList, isDispatcherRole, permitLabels, taskStatus } from '#/api/fieldwork';
import { requestClient } from '#/api/request';
import PhotoCapture from './PhotoCapture.vue';
import PhotoEvidence from './PhotoEvidence.vue';
import { useRecords } from './useRecords';

const route = useRoute();
const router = useRouter();
const { isMobile } = usePreferences();
const user = useUserStore();
const { rows, loading, failed, load } = useRecords(getTaskList);
const search = ref('');
const status = ref(typeof route.query.status === 'string' ? route.query.status : '');
const type = ref('');
const ownerScope = ref(route.query.mine === '1' ? 'mine' : '');
const taskId = computed(() => {
  if (typeof route.query.task !== 'string') return undefined;
  const id = Number(route.query.task);
  return Number.isSafeInteger(id) && id > 0 ? id : undefined;
});
const mobileDetail = computed(() => isMobile.value && taskId.value != null);
const uploading = ref(false);
const notes = ref<Record<number, string>>({});
const savingNote = ref<number>();
const permitTarget = ref<{ permit: RequiredPermit; index: number }>();
const owner = ref('');
const admin = computed(() => isDispatcherRole(user.userRoles));
const selected = computed(() => rows.value.find((task) => task.id === taskId.value));
const canExecute = computed(() => String(selected.value?.assignee_id) === user.userInfo?.userId);
const list = computed(() => rows.value.filter((task) =>
  (!status.value || task.status === status.value) && (!type.value || task.kind === type.value)
  && (ownerScope.value !== 'mine' || String(task.assignee_id) === user.userInfo?.userId)
  && [task.title, task.project_name, task.area?.name, task.assignee?.real_name, task.work_point, task.process_name].join(' ').includes(search.value.trim()),
));
const taskDays = computed(() => {
  const days = new Map<string, Task[]>();
  for (const task of list.value) {
    const day = dateTime(task.created_at).split(' ')[0] || '日期未记录';
    const group = days.get(day) || [];
    group.push(task);
    days.set(day, group);
  }
  return [...days];
});
const columns = [
  { title: '任务', key: 'title' }, { title: '类型', key: 'kind' }, { title: '执行人', key: 'assignee' },
  { title: '状态', key: 'status' }, { title: '创建时间', key: 'created' }, { title: '操作', key: 'operation' },
];
watch(() => route.query.status, (value) => { status.value = typeof value === 'string' ? value : ''; });
const detailHeading = ref<HTMLElement>();
watch(taskId, (id, previousId) => {
  notes.value = {};
  permitTarget.value = undefined;
  if (!isMobile.value) return;
  if (id) detailHeading.value?.focus({ preventScroll: true });
  else if (previousId) document.getElementById(`task-link-${previousId}`)?.focus({ preventScroll: true });
}, { flush: 'post' });

const taskLink = (id: number) => ({
  path: route.path,
  query: { ...route.query, task: String(id) },
  state: { fromTaskList: true },
});

function closeTask() {
  if (history.state?.fromTaskList) router.back();
  else void router.replace({ query: { ...route.query, task: undefined } });
}

const checkedCount = (task: Task) => task.checklist_items.filter((item) => item.status === 'checked').length;
const progress = (task: Task) => Math.round(checkedCount(task) / Math.max(1, task.checklist_items.length) * 100);

const guidance = computed(() => new Map(selected.value?.checklist_items.map((item) => {
  const raw = item.measure || '';
  const inspection = item.inspection_points?.trim() || raw.match(/排查要点[:：]\s*([\s\S]*?)(?=\n拍照要求[:：]|\n整改要求[:：]|$)/)?.[1]?.trim();
  const photo = item.photo_requirements?.trim() || raw.match(/拍照要求[:：]\s*([\s\S]*?)(?=\n整改要求[:：]|$)/)?.[1]?.trim();
  const measure = raw.match(/整改要求[:：]\s*([\s\S]*)$/)?.[1]?.trim() || (/排查要点[:：]|拍照要求[:：]/.test(raw) ? '' : raw.trim());
  return [item, { inspection, photo, measure }] as const;
})));

async function editNote(item: CheckItem) {
  if (item.id == null || notes.value[item.id] !== undefined) return;
  notes.value[item.id] = item.note ?? '';
  await nextTick();
  document.getElementById(`task-note-${item.id}`)?.focus({ preventScroll: true });
}

async function closeNote(id: number) {
  delete notes.value[id];
  await nextTick();
  document.getElementById(`task-note-button-${id}`)?.focus({ preventScroll: true });
}

async function saveNote(item: CheckItem) {
  const task = selected.value;
  const id = item.id;
  if (!task || id == null || savingNote.value != null || uploading.value || loading.value) return;
  const draft = notes.value[id];
  if (draft === undefined) return;
  const note = draft.trim();
  if (note === (item.note ?? '')) {
    await closeNote(id);
    return;
  }
  savingNote.value = id;
  try {
    const saved = await requestClient.put<{ note: string | null }>(`/tasks/${task.id}/items/${id}/note`, { note });
    rows.value = rows.value.map((row) => row.id === task.id ? {
      ...row,
      checklist_items: row.checklist_items.map((entry) => entry.id === id
        ? { ...entry, note: saved.note ?? undefined }
        : entry),
    } : row);
    if (taskId.value === task.id && notes.value[id] === draft) await closeNote(id);
    message.success('备注已保存');
  } catch { /* The request client reports the error; keep the draft for retry. */ }
  finally { savingNote.value = undefined; }
}

async function uploadItem(item: CheckItem, photo: File) {
  if (!selected.value || uploading.value || savingNote.value != null || item.id == null) return;
  uploading.value = true;
  const id = item.id;
  try {
    const action = item.status === 'checked' ? 'add-photo' : 'check';
    await requestClient.post('/tasks/' + selected.value.id + '/items/' + id + '/' + action,
      formData({ photo }));
    await load();
    message.success('照片已上传');
  } catch { /* The failed operation is reported by the request client. */ }
  finally { uploading.value = false; }
}
async function uploadPermit(photo: File) {
  if (!selected.value || !permitTarget.value || !owner.value.trim() || uploading.value || savingNote.value != null) return;
  uploading.value = true;
  try {
    const { index, permit } = permitTarget.value;
    await requestClient.post('/tasks/' + selected.value.id + '/permits/' + index + '/photo',
      formData({ photo, responsible_person: owner.value.trim(), description: permit.description || permit.reason || '' }));
    permitTarget.value = undefined;
    await load();
    message.success('作业票已上传');
  } catch { /* The failed operation is reported by the request client. */ }
  finally { uploading.value = false; }
}
function remove(task: Task) {
  Modal.confirm({
    title: '删除任务 ' + task.title + '？', okType: 'danger',
    onOk: async () => { await requestClient.delete('/tasks/' + task.id); await load(); },
  });
}
</script>

<template>
  <Page :header-class="isMobile ? 'items-center px-3 py-2.5' : undefined" :content-class="isMobile ? 'p-3' : undefined">
    <template #title>
      <div class="flex min-w-0 items-center gap-2">
        <Button v-if="mobileDetail" class="size-11 shrink-0" type="text" aria-label="返回任务列表" title="返回任务列表" @click="closeTask">
          <template #icon><ArrowLeft :size="20" aria-hidden="true" /></template>
        </Button>
        <h1 class="text-lg font-semibold">{{ mobileDetail ? '任务详情' : admin ? '任务执行监控' : '我的任务' }}</h1>
      </div>
    </template>
    <template v-if="isMobile && !mobileDetail" #extra>
      <Button :loading="loading" aria-label="刷新任务" @click="load"><template #icon><RotateCw :size="16" /></template></Button>
    </template>
    <Card v-if="!mobileDetail" :bordered="!isMobile" :body-style="isMobile ? { padding: 0 } : undefined" :class="{ 'bg-transparent!': isMobile }">
      <template v-if="!isMobile" #extra><Button :loading="loading" @click="load">刷新</Button></template>
      <div class="mb-4 grid min-w-0 grid-cols-2 gap-2 md:flex md:flex-wrap md:gap-3">
        <Input v-model:value="search" allow-clear placeholder="搜索任务、区域或执行人" aria-label="搜索任务" class="col-span-2 min-w-0 md:max-w-[21rem]" />
        <Select v-model:value="status" aria-label="任务状态" class="min-w-0 md:w-32"
          :options="[{ value: '', label: '全部状态' }, ...Object.entries(taskStatus).map(([value, entry]) => ({ value, label: entry.text }))]" />
        <Select v-model:value="type" aria-label="任务类型" class="min-w-0 md:w-32"
          :options="[{ value: '', label: '全部类型' }, { value: 'safety', label: '安全任务' }, { value: 'quality', label: '质量任务' }]" />
        <Select v-if="admin" v-model:value="ownerScope" aria-label="任务归属" class="col-span-2 min-w-0 md:w-32"
          :options="[{ value: '', label: '全部任务' }, { value: 'mine', label: '指派给我' }]" />
      </div>
      <Alert v-if="failed" class="mb-4" message="任务加载失败" type="error" />
      <div v-if="isMobile" class="grid min-w-0 gap-4">
        <p v-if="loading && !rows.length" role="status">正在加载任务…</p>
        <Empty v-else-if="!list.length && !failed" description="暂无任务" />
        <section v-for="[day, tasks] in taskDays" :key="day" :aria-label="day" class="grid min-w-0 gap-2">
          <h2 class="text-muted-foreground flex flex-wrap gap-2 text-sm"><time>{{ day }}</time><span>{{ tasks.length }} 条任务</span></h2>
          <article v-for="task in tasks" :key="task.id" class="bg-card border-border grid min-w-0 gap-2 rounded-lg border p-3">
            <RouterLink :id="`task-link-${task.id}`" :to="taskLink(task.id)" class="text-primary block font-semibold [overflow-wrap:anywhere]">{{ task.title }}</RouterLink>
            <div class="flex flex-wrap items-center gap-1.5">
              <Tag :color="task.kind === 'quality' ? 'cyan' : 'blue'">{{ task.kind === 'quality' ? '质量' : '安全' }}</Tag>
              <Tag :color="taskStatus[task.status]?.color">{{ taskStatus[task.status]?.text || task.status }}</Tag>
            </div>
            <p class="text-muted-foreground text-sm [overflow-wrap:anywhere]">{{ [task.project_name, task.area?.name, task.work_point, task.process_name].filter(Boolean).join(' · ') || '未填写作业区域' }}</p>
            <p class="text-muted-foreground text-sm [overflow-wrap:anywhere]">{{ task.assignee?.real_name || task.assignee?.username || '—' }} · {{ dateTime(task.created_at) }}</p>
            <div class="border-border flex flex-wrap items-center justify-between gap-2 border-t pt-2">
              <RouterLink :to="taskLink(task.id)" class="text-primary py-1">检查清单 {{ checkedCount(task) }}/{{ task.checklist_items.length }}</RouterLink>
              <Button v-if="admin" danger type="link" size="small" @click="remove(task)">删除</Button>
            </div>
          </article>
        </section>
      </div>
      <ResponsiveTable v-else :columns="columns" :data-source="list" row-key="id" :loading="loading" :scroll="{ x: 700 }" size="middle">
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'title'">
            <RouterLink :to="taskLink(record.id)" class="text-primary font-medium [overflow-wrap:anywhere]">{{ record.title }}</RouterLink>
            <div class="text-muted-foreground text-xs">{{ record.project_name || record.area?.name }} {{ record.work_point }} {{ record.process_name }}</div>
          </template>
          <Tag v-if="column.key === 'kind'" :color="record.kind === 'quality' ? 'cyan' : 'blue'">{{ record.kind === 'quality' ? '质量' : '安全' }}</Tag>
          <template v-if="column.key === 'assignee'">{{ record.assignee?.real_name || record.assignee?.username || '—' }}</template>
          <Tag v-if="column.key === 'status'" :color="taskStatus[record.status]?.color">{{ taskStatus[record.status]?.text || record.status }}</Tag>
          <template v-if="column.key === 'created'">{{ dateTime(record.created_at) }}</template>
          <Space v-if="column.key === 'operation'">
            <Button size="small" @click="router.push(taskLink(record.id))">详情</Button>
            <Button v-if="admin" danger type="link" size="small" @click="remove(record as Task)">删除</Button>
          </Space>
        </template>
      </ResponsiveTable>
    </Card>
    <component :is="mobileDetail ? 'section' : Modal" v-if="taskId != null"
      v-bind="mobileDetail ? { 'aria-label': '任务检查详情' } : { open: true, title: selected?.title || '任务详情', footer: null, width: 1040 }" @cancel="closeTask">
      <div v-if="selected" class="grid min-w-0 gap-4 [overflow-wrap:anywhere]">
        <div v-if="mobileDetail" class="bg-card border-border grid min-w-0 gap-2 rounded-lg border p-3">
          <h2 ref="detailHeading" tabindex="-1" class="text-base font-semibold">{{ selected.title }}</h2>
          <p v-if="selected.project_name || selected.area?.name || selected.work_point || selected.process_name" class="text-muted-foreground text-sm">{{ [selected.project_name, selected.area?.name, selected.work_point, selected.process_name].filter(Boolean).join(' · ') }}</p>
          <p class="text-muted-foreground text-sm">{{ selected.assignee?.real_name || selected.assignee?.username || '—' }} · {{ dateTime(selected.created_at) }}</p>
          <p class="text-sm">已检查 {{ checkedCount(selected) }}/{{ selected.checklist_items.length }}</p>
          <Progress :percent="progress(selected)" /></div>
        <div v-else><span class="text-muted-foreground">{{ selected.area?.name }} · {{ selected.assignee?.real_name }}</span>
          <Progress :percent="progress(selected)" /></div>
        <section v-if="selected.required_permits?.length" class="min-w-0">
          <h2 class="mb-2 font-semibold">作业票据</h2>
          <div class="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-3 md:grid-cols-3">
            <Card v-for="(permit, index) in selected.required_permits" :key="index" class="min-w-0" size="small" :title="permitLabels[permit.type] || permit.type">
              <p class="mb-2 whitespace-pre-wrap">{{ permit.description || permit.reason }}</p>
              <PhotoEvidence v-if="permit.photo_url" :value="permit.photo_url" alt="作业票据照片" />
              <Button v-if="canExecute" class="mt-2" @click="permitTarget = { permit, index }; owner = ''">{{ permit.photo_url ? '重拍' : '上传作业票' }}</Button>
            </Card>
          </div>
        </section>
        <section class="min-w-0" aria-labelledby="task-checklist">
          <h2 id="task-checklist" class="mb-2 font-semibold">{{ selected.kind === 'quality' ? '质量检查清单' : '风险巡检清单' }}（{{ selected.checklist_items.length }} 项）</h2>
          <div class="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-3" :class="admin && !canExecute ? 'md:grid-cols-2 xl:grid-cols-4' : 'md:grid-cols-2'">
            <Card v-for="(item, index) in selected.checklist_items" :key="item.id ?? index" class="min-w-0" size="small" :title="'检查项 ' + (index + 1)">
              <template #extra><Tag :color="item.status === 'checked' ? 'green' : 'orange'">{{ item.status === 'checked' ? '已检查' : '待检查' }}</Tag></template>
              <p class="font-medium whitespace-pre-wrap">{{ item.risk_description }}</p>
              <dl v-if="canExecute || !admin" class="mt-3 grid min-w-0 gap-3 text-sm">
                <div v-if="guidance.get(item)?.inspection"><dt class="font-semibold">{{ selected.kind === 'quality' ? '检查要点' : '如何排查' }}</dt><dd class="mt-1 whitespace-pre-wrap">{{ guidance.get(item)?.inspection }}</dd></div>
                <div v-if="guidance.get(item)?.photo"><dt class="font-semibold">必须拍什么照片</dt><dd class="mt-1 whitespace-pre-wrap">{{ guidance.get(item)?.photo }}</dd></div>
                <div v-if="guidance.get(item)?.measure"><dt class="font-semibold">发现问题怎么处理</dt><dd class="mt-1 whitespace-pre-wrap">{{ guidance.get(item)?.measure }}</dd></div>
              </dl>
              <PhotoEvidence v-if="item.photo_url" :value="item.photo_url" alt="检查项照片" />
              <p v-if="item.note && (item.id == null || notes[item.id] === undefined)" class="text-muted-foreground mt-2 text-sm whitespace-pre-wrap">现场备注：{{ item.note }}</p>
              <p v-if="item.checked_at" class="text-muted-foreground mt-2 text-xs">完成时间：{{ dateTime(item.checked_at) }}</p>
              <div v-if="canExecute && item.id != null" class="mt-2 grid gap-2">
                <div class="flex flex-wrap items-center gap-2">
                  <PhotoCapture :label="item.photo_url ? '追加照片' : '现场拍照'" :loading="uploading || savingNote != null" @photo="(photo) => uploadItem(item, photo)" />
                  <Button :id="`task-note-button-${item.id}`" :aria-controls="`task-note-form-${item.id}`"
                    :aria-expanded="notes[item.id] !== undefined" @click="editNote(item)">
                    <MessageSquareCode :size="15" aria-hidden="true" /> {{ item.note ? '编辑备注' : '添加备注' }}
                  </Button>
                </div>
                <form v-if="notes[item.id] !== undefined" :id="`task-note-form-${item.id}`" method="post"
                  :aria-labelledby="`task-note-label-${item.id}`" class="grid min-w-0 gap-2" @submit.prevent="saveNote(item)">
                  <label :id="`task-note-label-${item.id}`" :for="`task-note-${item.id}`" class="text-sm font-medium">现场备注</label>
                  <Input.TextArea :id="`task-note-${item.id}`" v-model:value="notes[item.id]" name="note" :rows="2"
                    :maxlength="1000" :readonly="savingNote === item.id" placeholder="例如：设备运行中，停机后补拍" />
                  <div class="flex flex-wrap items-center gap-2">
                    <Button type="primary" html-type="submit" :loading="savingNote === item.id"
                      :disabled="uploading || loading || savingNote != null">保存备注</Button>
                    <Button html-type="button" :disabled="savingNote === item.id" @click="closeNote(item.id)">取消</Button>
                  </div>
                </form>
              </div>
            </Card>
          </div>
        </section>
      </div>
      <Alert v-else-if="failed" message="任务加载失败" type="error" />
      <p v-else-if="loading" role="status">正在加载任务…</p>
      <Empty v-else description="未找到这一任务" />
    </component>
    <Modal :open="Boolean(permitTarget)" title="作业票负责人" :footer="null" @cancel="permitTarget = undefined">
      <label for="field-permit-owner" class="mb-2 block">负责人</label>
      <Input id="field-permit-owner" v-model:value="owner" :maxlength="50" />
      <div v-if="owner.trim()" class="mt-3"><PhotoCapture label="现场拍照" :loading="uploading || savingNote != null" @photo="uploadPermit" /></div>
    </Modal>
  </Page>
</template>
