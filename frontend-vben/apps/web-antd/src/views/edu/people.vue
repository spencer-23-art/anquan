<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { message } from 'ant-design-vue';
import {
  ArrowUpToLine,
  ChevronLeft,
  ChevronRight,
  Download,
  HardHat,
  RefreshCw,
  Search,
  ShieldCheck,
  Trash2,
  Users,
  X,
} from '@vben/icons';
import { useUserStore } from '@vben/stores';
import { canEditEdu } from '#/api/fieldwork';
import {
  eduAreaFilter,
  eduAssetUrl,
  eduGet,
  eduPost,
  fetchEduAreas,
  formatEduAreaScopeLabel,
  syncEduAreaFilterWithContext,
  triggerEduDownload,
  type EduAreaContext,
  type EduInvite,
  type EduOrganization,
  type EduPerson,
  type EduPersonDetail,
} from '#/api/edu';
import EduModal from './components/EduModal.vue';
import EduSlidingTabs from './components/EduSlidingTabs.vue';
import PersonDetailDrawer from './components/PersonDetailDrawer.vue';
import PersonFormModal from './components/PersonFormModal.vue';
import QrCodeModal from './components/QrCodeModal.vue';
import './edu-system.css';

interface ColumnPref {
  org: boolean;
  job: boolean;
  edu: boolean;
  date: boolean;
}

const COL_PREF_KEY = 'edu.roster.columns.v2';
const defaultCols: ColumnPref = { org: true, job: true, edu: true, date: true };

const STAGE_LABELS: Record<string, string> = {
  passed: '三级考核合格',
  training: '待完成教育',
  expiring: '证件临期提醒',
  special: '特殊工种',
  pending: '待审核',
  exam: '待考试',
  signature: '待签字确认',
  complete: '资料齐全',
};

const route = useRoute();
const router = useRouter();
const userStore = useUserStore();

const loading = ref(false);
const errorText = ref('');
const q = ref('');
const status = ref<'active' | 'exited' | ''>('');
const stage = ref('');
const companyId = ref<number>(0);
const teamId = ref<number>(0);
const page = ref(1);

const pageData = ref<{ items: EduPerson[]; total: number; page: number; limit: number }>({
  items: [],
  total: 0,
  page: 1,
  limit: 20,
});
const organizations = ref<EduOrganization[]>([]);
const areaContext = ref<EduAreaContext | null>(null);
const selectedRowKeys = ref<number[]>([]);
const selectingAll = ref(false);
const exporting = ref(false);
const batchBusy = ref(false);
const deleteConfirmOpen = ref(false);

// Filter popover & column settings modal
const filterOpen = ref(false);
const filterMenuRef = ref<HTMLDivElement | null>(null);
const colModalOpen = ref(false);
const colPref = ref<ColumnPref>(
  (() => {
    try {
      const raw = localStorage.getItem(COL_PREF_KEY);
      return raw ? { ...defaultCols, ...JSON.parse(raw) } : { ...defaultCols };
    } catch {
      return { ...defaultCols };
    }
  })(),
);

// Checkbox indeterminate refs
const selectAllDesktopRef = ref<HTMLInputElement | null>(null);
const selectAllMobileRef = ref<HTMLInputElement | null>(null);

// Pull-to-refresh on mobile
const pullDistance = ref(0);
const refreshingPull = ref(false);
let pullStartY = 0;

// Debounced search timer
let searchTimer: ReturnType<typeof setTimeout> | null = null;
let initialized = false;

// Person add/edit modal & detail drawer
const editorOpen = ref(false);
const editingPerson = ref<EduPerson | EduPersonDetail | null>(null);
const detailOpen = ref(false);
const detailPersonId = ref<number | null>(null);

// QR modal & registration team picker
const regConfigOpen = ref(false);
const regAreaId = ref<number | undefined>();
const regTeamId = ref<number | undefined>();
const qrOpen = ref(false);
const qrTitle = ref('');
const qrSubtitle = ref('');
const qrUrl = ref('');
const qrExpires = ref('');
const qrLoading = ref(false);
const qrKind = ref<'register' | 'worker'>('register');
const qrTargetPersonId = ref<number | undefined>();

// Excel import modal
const importOpen = ref(false);
const importUploading = ref(false);
const importConfirming = ref(false);
const importAreaId = ref<number | undefined>();
const importCompanyId = ref<number | undefined>();
const importTeamId = ref<number | undefined>();
const importPreview = ref<{
  id: string;
  valid: number;
  total: number;
  rows: { row: number; name: string; id_masked: string; error: string }[];
} | null>(null);

const canEdit = computed(() => canEditEdu(userStore.userRoles));
const areaOptions = computed(() => areaContext.value?.items || []);
const defaultAreaId = computed(
  () =>
    (eduAreaFilter.value > 0 ? eduAreaFilter.value : null) ??
    areaContext.value?.managed_area_id ??
    (areaOptions.value.length === 1 ? (areaOptions.value[0]?.id ?? null) : null),
);
const isUnboundNonAdmin = computed(() =>
  Boolean(areaContext.value && !areaContext.value.is_unrestricted && !areaContext.value.managed_area_id),
);
const areaScopeLabel = computed(() => formatEduAreaScopeLabel(areaContext.value, eduAreaFilter.value));

const statusTabs = computed(() => [
  { key: 'all', label: '全部人员' },
  { key: 'active', label: '当前在场' },
  { key: 'exited', label: '已退场' },
]);

const companies = computed(() => organizations.value.filter((o) => o.kind === 'company'));
const teams = computed(() =>
  organizations.value.filter((o) => o.kind === 'team' && (!companyId.value || o.parent_id === companyId.value)),
);
const importTeams = computed(() =>
  organizations.value.filter((o) => o.kind === 'team' && (!importCompanyId.value || o.parent_id === importCompanyId.value)),
);

const totalPages = computed(() => Math.max(1, Math.ceil((pageData.value.total || 0) / 20)));
const hasExtraFilters = computed(
  () => stage.value === 'special' || companyId.value !== 0 || teamId.value !== 0,
);
const activeStageLabel = computed(() => (stage.value ? STAGE_LABELS[stage.value] || stage.value : ''));

const allMatchingSelected = computed(
  () => pageData.value.total > 0 && selectedRowKeys.value.length === pageData.value.total,
);
const someMatchingSelected = computed(() => selectedRowKeys.value.length > 0 && !allMatchingSelected.value);
const selectedNames = computed(() =>
  pageData.value.items.filter((p) => selectedRowKeys.value.includes(p.id)).map((p) => p.name),
);

watch(someMatchingSelected, (val) => {
  if (selectAllDesktopRef.value) selectAllDesktopRef.value.indeterminate = val;
  if (selectAllMobileRef.value) selectAllMobileRef.value.indeterminate = val;
});

function closeOutsideFilter(ev: PointerEvent) {
  if (!filterMenuRef.value?.contains(ev.target as Node)) {
    filterOpen.value = false;
  }
}

function closeEscapeFilter(ev: KeyboardEvent) {
  if (ev.key === 'Escape') filterOpen.value = false;
}

watch(filterOpen, (open) => {
  if (open) {
    document.addEventListener('pointerdown', closeOutsideFilter);
    document.addEventListener('keydown', closeEscapeFilter);
  } else {
    document.removeEventListener('pointerdown', closeOutsideFilter);
    document.removeEventListener('keydown', closeEscapeFilter);
  }
});

onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', closeOutsideFilter);
  document.removeEventListener('keydown', closeEscapeFilter);
  if (searchTimer) clearTimeout(searchTimer);
});

watch(q, () => {
  if (!initialized) return;
  if (searchTimer) clearTimeout(searchTimer);
  searchTimer = setTimeout(() => {
    page.value = 1;
    selectedRowKeys.value = [];
    void loadPeople();
  }, 260);
});

function saveColPref() {
  try {
    localStorage.setItem(COL_PREF_KEY, JSON.stringify(colPref.value));
  } catch {
    // ignore storage errors
  }
}

function formatCompactDate(val?: string | null) {
  if (!val) return '—';
  const normalized = val.includes('T') ? val : val.replace(' ', 'T') + (val.length > 10 ? '+08:00' : 'T00:00:00+08:00');
  const d = new Date(normalized);
  if (Number.isNaN(d.getTime())) return val;
  const nowYear = new Date().getFullYear();
  const y = Number(new Intl.DateTimeFormat('en-US', { timeZone: 'Asia/Shanghai', year: 'numeric' }).format(d));
  return new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai',
    month: '2-digit',
    day: '2-digit',
    ...(y !== nowYear ? { year: 'numeric' } : {}),
  }).format(d);
}

async function loadOrgs() {
  try {
    organizations.value = await eduGet<EduOrganization[]>('/organizations');
  } catch {
    // ignore background error
  }
}

async function loadAreas() {
  try {
    const res = await fetchEduAreas();
    areaContext.value = res;
    syncEduAreaFilterWithContext(res);
    const preferredArea =
      (eduAreaFilter.value > 0 ? eduAreaFilter.value : undefined) ??
      res.managed_area_id ??
      (res.items.length === 1 ? res.items[0]?.id : undefined);
    if (regAreaId.value === undefined) regAreaId.value = preferredArea;
    if (importAreaId.value === undefined) importAreaId.value = preferredArea;
  } catch {
    // ignore background error
  }
}

async function loadPeople() {
  loading.value = true;
  errorText.value = '';
  try {
    const params = new URLSearchParams();
    if (q.value.trim()) params.set('q', q.value.trim());
    if (status.value) params.set('status', status.value);
    if (eduAreaFilter.value !== 0) params.set('area_id', String(eduAreaFilter.value));
    if (companyId.value) params.set('company_id', String(companyId.value));
    if (teamId.value) params.set('team_id', String(teamId.value));
    if (stage.value) params.set('stage', stage.value);
    params.set('page', String(page.value));
    params.set('limit', '20');

    pageData.value = await eduGet<{ items: EduPerson[]; total: number; page: number; limit: number }>(
      `/people?${params.toString()}`,
    );
  } catch (err: any) {
    errorText.value = err?.message || '人员名册加载失败';
  } finally {
    loading.value = false;
  }
}

function applyRouteQuery() {
  const qs = route.query;
  if (typeof qs.status === 'string') {
    status.value = qs.status === 'exited' || qs.status === 'active' ? qs.status : '';
  }
  if (typeof qs.stage === 'string') stage.value = qs.stage;
  if (typeof qs.q === 'string') q.value = qs.q;
  if (qs.new === '1') {
    if (canEdit.value) openCreate();
    const { new: _, ...rest } = route.query;
    void router.replace({ query: rest });
  }
  if (typeof qs.person === 'string' && Number(qs.person) > 0) {
    openDetail(Number(qs.person));
  }
}

watch(() => route.query, applyRouteQuery, { immediate: true });

onMounted(async () => {
  await loadAreas();
  await Promise.all([loadOrgs(), loadPeople()]);
  initialized = true;
});

function setStatusTab(key: string) {
  status.value = key === 'active' ? 'active' : key === 'exited' ? 'exited' : '';
  page.value = 1;
  selectedRowKeys.value = [];
  void loadPeople();
}

function toggleSpecialWork() {
  stage.value = stage.value === 'special' ? '' : 'special';
  page.value = 1;
  selectedRowKeys.value = [];
  void loadPeople();
}

function clearStage() {
  stage.value = '';
  const nextQuery = { ...route.query };
  delete nextQuery.stage;
  void router.replace({ query: nextQuery });
  page.value = 1;
  selectedRowKeys.value = [];
  void loadPeople();
}

function openCreate() {
  editingPerson.value = null;
  editorOpen.value = true;
}

async function openEditByRow(p: EduPerson) {
  try {
    editingPerson.value = await eduGet<EduPersonDetail>(`/people/${p.id}`);
    editorOpen.value = true;
  } catch (err: any) {
    message.error(err?.message || '读取人员资料失败');
  }
}

function openDetail(id: number) {
  detailPersonId.value = id;
  detailOpen.value = true;
}

function onRowClick(ev: MouseEvent, p: EduPerson) {
  const target = ev.target as HTMLElement | null;
  if (target?.closest('.check-col, .edu-table-actions-col, button, a, input, label')) {
    return;
  }
  openDetail(p.id);
}

function toggleSelectRow(id: number, checked: boolean) {
  if (checked) {
    if (!selectedRowKeys.value.includes(id)) selectedRowKeys.value = [...selectedRowKeys.value, id];
  } else {
    selectedRowKeys.value = selectedRowKeys.value.filter((x) => x !== id);
  }
}

async function toggleSelectAll(checked: boolean) {
  if (!checked) {
    selectedRowKeys.value = [];
    return;
  }
  if (!pageData.value.total) return;
  if (pageData.value.total <= pageData.value.items.length) {
    selectedRowKeys.value = pageData.value.items.map((p) => p.id);
    return;
  }
  selectingAll.value = true;
  try {
    const params = new URLSearchParams();
    if (q.value.trim()) params.set('q', q.value.trim());
    if (status.value) params.set('status', status.value);
    if (eduAreaFilter.value !== 0) params.set('area_id', String(eduAreaFilter.value));
    if (companyId.value) params.set('company_id', String(companyId.value));
    if (teamId.value) params.set('team_id', String(teamId.value));
    if (stage.value) params.set('stage', stage.value);
    const res = await eduGet<{ ids: number[]; total: number }>(`/people-ids?${params.toString()}`);
    selectedRowKeys.value = res.ids;
  } catch (err: any) {
    message.error(err?.message || '全选失败');
  } finally {
    selectingAll.value = false;
  }
}

async function exportRoster() {
  exporting.value = true;
  try {
    const out = await eduPost<{ url: string; name: string }>('/exports', {
      kind: 'roster',
      person_ids: selectedRowKeys.value,
      area_id: eduAreaFilter.value > 0 ? eduAreaFilter.value : undefined,
    });
    triggerEduDownload(out.url, out.name);
    message.success('花名册已生成，并保存到资料中心');
  } catch (err: any) {
    message.error(err?.message || '导出失败');
  } finally {
    exporting.value = false;
  }
}

async function exportSelected(kind: 'person-pdf' | 'person-zip') {
  if (!selectedRowKeys.value.length) return;
  batchBusy.value = true;
  try {
    const out = await eduPost<{ url: string; name: string }>('/exports', {
      kind,
      person_ids: selectedRowKeys.value,
    });
    triggerEduDownload(out.url, out.name);
    message.success('导出文件已生成');
  } catch (err: any) {
    message.error(err?.message || '导出失败');
  } finally {
    batchBusy.value = false;
  }
}

async function batchDelete() {
  if (!selectedRowKeys.value.length || batchBusy.value) return;
  batchBusy.value = true;
  try {
    const res = await eduPost<{ deleted: number; ids: number[] }>('/people/batch-delete', {
      person_ids: selectedRowKeys.value,
    });
    deleteConfirmOpen.value = false;
    selectedRowKeys.value = [];
    if (detailPersonId.value && res.ids.includes(detailPersonId.value)) {
      detailOpen.value = false;
    }
    message.success(`已删除 ${res.deleted} 位人员`);
    await loadPeople();
  } catch (err: any) {
    message.error(err?.message || '删除失败');
  } finally {
    batchBusy.value = false;
  }
}

async function generateRegisterQr() {
  regConfigOpen.value = false;
  qrKind.value = 'register';
  qrTargetPersonId.value = undefined;
  qrTitle.value = '工地人员自助进场登记二维码';
  qrSubtitle.value = '新入场工人微信扫码即可填报信息与上传证件（有效期 1 天）';
  qrLoading.value = true;
  qrOpen.value = true;
  try {
    const invite = await eduPost<EduInvite>('/invitations', {
      kind: 'register',
      area_id: regAreaId.value ?? null,
      team_id: regTeamId.value ?? null,
    });
    qrUrl.value = invite.url;
    qrExpires.value = invite.expires_at;
  } catch (err: any) {
    message.error(err?.message || '生成登记二维码失败');
    qrOpen.value = false;
  } finally {
    qrLoading.value = false;
  }
}

async function regenerateQr() {
  qrLoading.value = true;
  try {
    const invite = await eduPost<EduInvite>('/invitations', {
      kind: qrKind.value,
      person_id: qrKind.value === 'worker' ? qrTargetPersonId.value : undefined,
      team_id: qrKind.value === 'register' ? (regTeamId.value ?? null) : undefined,
    });
    qrUrl.value = invite.url;
    qrExpires.value = invite.expires_at;
  } catch (err: any) {
    message.error(err?.message || '重新生成失败');
  } finally {
    qrLoading.value = false;
  }
}

async function onImportFile(ev: Event) {
  const input = ev.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = '';
  if (!file) return;
  importUploading.value = true;
  try {
    const fd = new FormData();
    fd.append('file', file);
    importPreview.value = await eduPost('/people-import/preview', fd);
  } catch (err: any) {
    message.error(err?.message || '解析 Excel 失败');
  } finally {
    importUploading.value = false;
  }
}

async function confirmImport() {
  if (!importPreview.value?.id) return;
  importConfirming.value = true;
  try {
    const res = await eduPost<{ imported: number }>('/people-import/confirm', {
      job_id: importPreview.value.id,
      area_id: importAreaId.value ?? null,
      company_id: importCompanyId.value ?? null,
      team_id: importTeamId.value ?? null,
    });
    message.success(`成功导入 ${res.imported} 名人员`);
    importOpen.value = false;
    importPreview.value = null;
    await loadPeople();
  } catch (err: any) {
    message.error(err?.message || '批量导入失败');
  } finally {
    importConfirming.value = false;
  }
}

function pipClass(lv: { completed: boolean; passed: boolean; educated: boolean }) {
  if (lv.completed) return 'done';
  if (lv.passed || lv.educated) return 'doing';
  return '';
}

function levelCaption(p: EduPerson) {
  if (p.complete) return '资料齐全';
  if (p.passed_levels === 3) return '待签字确认';
  return `已合格 ${p.passed_levels} / 3 级`;
}

function onPullStart(e: TouchEvent) {
  if (window.scrollY <= 4 && e.touches.length === 1) {
    pullStartY = e.touches[0]?.clientY ?? 0;
  } else {
    pullStartY = 0;
  }
}

function onPullMove(e: TouchEvent) {
  if (!pullStartY || refreshingPull.value || e.touches.length !== 1) return;
  const dy = (e.touches[0]?.clientY ?? 0) - pullStartY;
  if (dy > 8 && window.scrollY <= 4) {
    pullDistance.value = Math.min(72, Math.round(dy * 0.45));
  }
}

async function onPullEnd() {
  if (pullDistance.value >= 48 && !refreshingPull.value) {
    refreshingPull.value = true;
    await loadPeople();
    refreshingPull.value = false;
  }
  pullDistance.value = 0;
  pullStartY = 0;
}
</script>

<template>
  <div class="edu-scope" @touchstart.passive="onPullStart" @touchmove.passive="onPullMove" @touchend="onPullEnd">
    <div class="edu-page-shell">
      <div
        class="edu-pull-indicator"
        :style="{ height: refreshingPull ? '36px' : `${pullDistance}px`, opacity: pullDistance || refreshingPull ? 1 : 0 }"
      >
        <RefreshCw :size="14" :class="{ 'edu-spin': refreshingPull }" />
        <span>{{ refreshingPull ? '正在刷新花名册…' : pullDistance >= 48 ? '松开立即刷新' : '下拉刷新花名册' }}</span>
      </div>

      <!-- Header -->
      <header class="edu-page-head edu-roster-head">
        <div>
          <span class="edu-eyebrow">WORKFORCE DIRECTORY</span>
          <h1>人员花名册</h1>
          <p>每一位工友，一份清晰完整的档案。</p>
          <div v-if="areaScopeLabel || !canEdit" style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-top: 6px;">
            <span v-if="areaScopeLabel" class="edu-badge blue">区域：{{ areaScopeLabel }}</span>
            <span v-if="!canEdit" class="edu-badge amber">只读查看模式</span>
          </div>
        </div>
        <div v-if="canEdit" class="edu-page-actions edu-roster-actions">
          <button type="button" class="edu-btn" aria-label="扫码登记" @click="regConfigOpen = true">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <rect width="5" height="5" x="3" y="3" rx="1" />
              <rect width="5" height="5" x="16" y="3" rx="1" />
              <rect width="5" height="5" x="3" y="16" rx="1" />
              <path d="M21 16h-3a2 2 0 0 0-2 2v3" />
              <path d="M21 21v.01" />
              <path d="M12 7v3a2 2 0 0 1-2 2H7" />
              <path d="M3 12h.01" />
              <path d="M12 3h.01" />
              <path d="M12 16v.01" />
              <path d="M16 12h1" />
              <path d="M21 12v.01" />
              <path d="M12 21v-1" />
            </svg>
            <span>扫码登记</span>
          </button>
          <button type="button" class="edu-btn" aria-label="批量导入" @click="importOpen = true">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
              <polyline points="17 8 12 3 7 8" />
              <line x1="12" x2="12" y1="3" y2="15" />
            </svg>
            <span>批量导入</span>
          </button>
          <button type="button" class="edu-btn primary" @click="openCreate">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
              <circle cx="9" cy="7" r="4" />
              <line x1="19" x2="19" y1="8" y2="14" />
              <line x1="22" x2="16" y1="11" y2="11" />
            </svg>
            <span>录入人员</span>
          </button>
        </div>
      </header>

      <div
        v-if="isUnboundNonAdmin"
        class="edu-archive-note"
        style="margin-bottom: 14px; border-color: rgba(245, 158, 11, 0.38); background: rgba(245, 158, 11, 0.08);"
      >
        <Users :size="18" style="color: #d97706; flex-shrink: 0; margin-top: 2px;" />
        <div>
          <strong style="display: block; color: var(--edu-ink); font-size: 13px;">尚未绑定所属区域</strong>
          <p style="margin: 3px 0 0;">除超级管理员外，其他账号仅可查看本人负责区域的人员与三级教育档案；请联系管理员在“用户与授权”绑定区域。</p>
        </div>
      </div>

      <!-- Summary Banner -->
      <section class="edu-roster-summary">
        <span class="edu-roster-summary-count">
          <HardHat :size="20" />
          <strong>{{ pageData.total }}</strong>
          <span>位人员</span>
        </span>
        <p class="edu-roster-summary-note">
          <ShieldCheck :size="14" />
          人员信息与教育档案同步关联
        </p>
        <button
          v-if="canEdit"
          type="button"
          class="edu-btn sm edu-roster-summary-export"
          :disabled="exporting"
          @click="exportRoster"
        >
          <Download :size="14" />
          <span>{{ selectedRowKeys.length ? `导出所选 ${selectedRowKeys.length} 人` : '导出全部花名册' }}</span>
        </button>
      </section>

      <div v-if="errorText" class="edu-banner error">{{ errorText }}</div>

      <section class="edu-roster-panel">
        <!-- Single Centered Status Tab Bar + Optional Active Filter Chip -->
        <div class="edu-filter-tabs-bar">
          <EduSlidingTabs
            :value="status || 'all'"
            :items="statusTabs"
            aria-label="在退场筛选"
            @change="setStatusTab"
          />
          <div v-if="activeStageLabel" class="edu-tab-end">
            <span class="edu-filter-chip">
              筛选：{{ activeStageLabel }}
              <button type="button" aria-label="清除阶段筛选" @click="clearStage">
                <X :size="12" />
              </button>
            </span>
          </div>
        </div>

        <!-- Search & Filter Tools -->
        <div class="edu-table-tools">
          <label class="edu-search-field">
            <Search :size="15" />
            <input
              v-model="q"
              type="search"
              placeholder="搜索人员"
              @keydown.enter="page = 1; loadPeople()"
            />
            <button
              v-if="q"
              type="button"
              class="edu-icon-btn"
              style="width: 24px; height: 24px; min-width: 24px; border: 0;"
              aria-label="清空搜索"
              @click="q = ''; page = 1; loadPeople()"
            >
              <X :size="13" />
            </button>
          </label>

          <button
            type="button"
            class="edu-icon-btn edu-tool-round-btn"
            aria-label="刷新列表"
            title="刷新列表"
            :disabled="loading"
            @click="loadPeople"
          >
            <RefreshCw :size="15" :class="{ 'edu-spin': loading }" />
          </button>

          <div ref="filterMenuRef" class="edu-roster-filter-menu">
            <button
              type="button"
              class="edu-icon-btn edu-tool-round-btn edu-roster-filter-trigger"
              aria-label="筛选条件"
              :aria-expanded="filterOpen"
              @click="filterOpen = !filterOpen"
            >
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <line x1="21" x2="14" y1="4" y2="4" />
                <line x1="10" x2="3" y1="4" y2="4" />
                <line x1="21" x2="12" y1="12" y2="12" />
                <line x1="8" x2="3" y1="12" y2="12" />
                <line x1="21" x2="16" y1="20" y2="20" />
                <line x1="12" x2="3" y1="20" y2="20" />
                <line x1="14" x2="14" y1="2" y2="6" />
                <line x1="8" x2="8" y1="10" y2="14" />
                <line x1="16" x2="16" y1="18" y2="22" />
              </svg>
              <span v-if="hasExtraFilters" class="edu-roster-filter-dot" aria-hidden="true" />
            </button>

            <div v-if="filterOpen" class="edu-roster-filter-panel">
              <div class="edu-roster-filter-heading">
                <span>筛选人员</span>
                <button
                  type="button"
                  class="edu-text-link"
                  @click="filterOpen = false; colModalOpen = true"
                >
                  设置显示列
                </button>
              </div>

              <button
                type="button"
                class="edu-btn edu-special-work-filter"
                :aria-pressed="stage === 'special'"
                @click="toggleSpecialWork"
              >
                特殊工种
              </button>

              <div class="edu-field" style="margin: 0;">
                <div class="edu-field-control label-raised">
                  <select
                    v-model.number="companyId"
                    aria-label="按所属单位筛选"
                    @change="teamId = 0; page = 1; selectedRowKeys = []; loadPeople()"
                  >
                    <option :value="0">全部单位</option>
                    <option v-for="c in companies" :key="c.id" :value="c.id">{{ c.name }}</option>
                  </select>
                  <label>所属单位</label>
                </div>
              </div>

              <div class="edu-field" style="margin: 0;">
                <div class="edu-field-control label-raised">
                  <select
                    v-model.number="teamId"
                    aria-label="按所属班组筛选"
                    @change="page = 1; selectedRowKeys = []; loadPeople()"
                  >
                    <option :value="0">全部班组</option>
                    <option v-for="t in teams" :key="t.id" :value="t.id">{{ t.name }}</option>
                  </select>
                  <label>所属班组</label>
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- Desktop Conditional Selection Bar -->
        <div v-if="canEdit && selectedRowKeys.length > 0" class="edu-selection-bar">
          <span>已选择 <strong>{{ selectedRowKeys.length }}</strong> 人</span>
          <button type="button" class="edu-btn sm ghost" @click="selectedRowKeys = []">取消选择</button>
          <div style="margin-left: auto; display: flex; gap: 6px; flex-wrap: wrap;">
            <button type="button" class="edu-btn sm" :disabled="batchBusy" @click="exportSelected('person-pdf')">
              <Download :size="13" /> 合并 PDF
            </button>
            <button type="button" class="edu-btn sm" :disabled="batchBusy" @click="exportSelected('person-zip')">
              <Download :size="13" /> 打包 ZIP
            </button>
            <button
              type="button"
              class="edu-btn danger-solid sm edu-selection-delete-btn"
              :disabled="batchBusy"
              @click="deleteConfirmOpen = true"
            >
              <Trash2 :size="13" />
              <span>删除 ({{ selectedRowKeys.length }})</span>
            </button>
          </div>
        </div>

        <!-- Container-Responsive Roster Table / Mobile Cards -->
        <div class="edu-table-wrapper">
          <div
            v-if="canEdit && pageData.items.length > 0"
            class="edu-roster-mobile-select"
          >
            <label class="edu-roster-check-all">
              <input
                ref="selectAllMobileRef"
                type="checkbox"
                :checked="allMatchingSelected"
                :disabled="selectingAll || !pageData.total"
                @change="toggleSelectAll(($event.target as HTMLInputElement).checked)"
              />
              <span>{{ selectingAll ? '全选中…' : '全选' }}</span>
            </label>
            <button v-if="selectedRowKeys.length > 0" type="button" class="edu-text-link" @click="selectedRowKeys = []">
              取消选择
            </button>
            <button
              v-if="selectedRowKeys.length > 0"
              type="button"
              class="edu-btn danger-solid edu-selection-delete-btn"
              style="margin-left: auto;"
              :disabled="batchBusy"
              @click="deleteConfirmOpen = true"
            >
              <Trash2 :size="13" />
              <span>删除 ({{ selectedRowKeys.length }})</span>
            </button>
          </div>

          <div v-if="loading && !pageData.items.length" class="edu-loading">正在加载花名册数据…</div>
          <div v-else-if="!pageData.items.length" class="edu-empty">
            <span class="edu-empty-icon"><Users :size="24" /></span>
            <h3>暂无人员记录</h3>
            <p>{{ canEdit ? '使用「录入人员」新增档案，或点击上方切换筛选条件。' : '当前所属区域下暂无符合条件的档案记录，可调整筛选条件查看。' }}</p>
            <button v-if="canEdit" type="button" class="edu-btn primary" @click="openCreate">录入人员</button>
          </div>

          <table v-else :class="['edu-roster-table', { 'no-check': !canEdit }]">
            <thead>
              <tr>
                <th v-if="canEdit" class="check-col">
                  <label class="edu-roster-check-all">
                    <input
                      ref="selectAllDesktopRef"
                      type="checkbox"
                      :checked="allMatchingSelected"
                      :disabled="selectingAll || !pageData.total"
                      @change="toggleSelectAll(($event.target as HTMLInputElement).checked)"
                    />
                    <span>{{ selectingAll ? '全选中…' : '全选' }}</span>
                  </label>
                </th>
                <th scope="col">人员信息</th>
                <th v-if="colPref.org" scope="col">所属单位 / 班组</th>
                <th v-if="colPref.job" scope="col">工种</th>
                <th v-if="colPref.edu" scope="col">三级教育</th>
                <th v-if="colPref.date" scope="col">进场日期</th>
                <th scope="col" class="edu-table-actions-col">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="p in pageData.items"
                :key="p.id"
                :class="['edu-roster-row-clickable', { selected: selectedRowKeys.includes(p.id) }]"
                @click="onRowClick($event, p)"
              >
                <td v-if="canEdit" class="check-col">
                  <label class="edu-roster-check-hit">
                    <input
                      type="checkbox"
                      :aria-label="`选择 ${p.name}`"
                      :checked="selectedRowKeys.includes(p.id)"
                      @change="toggleSelectRow(p.id, ($event.target as HTMLInputElement).checked)"
                    />
                  </label>
                </td>
                <th scope="row">
                  <button type="button" class="edu-person-cell" @click="openDetail(p.id)">
                    <span class="edu-avatar">
                      <img v-if="p.photo_id" :src="eduAssetUrl(p.photo_id, { thumbnail: 96 })" :alt="p.name" />
                      <span v-else>{{ p.name.slice(0, 1) }}</span>
                    </span>
                    <span>
                      <strong>
                        {{ p.name }}
                        <small class="gender-age">{{ p.gender || '—' }} / {{ p.age ?? '—' }}岁</small>
                      </strong>
                      <small class="edu-mono edu-person-card-identity">
                        {{ p.code }} · {{ p.id_card || p.id_masked }}{{ p.status !== 'active' ? ' · 已退场' : '' }}
                      </small>
                    </span>
                  </button>
                </th>
                <td v-if="colPref.org" data-col="org" data-label="所属单位 / 班组">
                  <strong class="cell-company">{{ p.company }}</strong>
                  <small>
                    {{ p.team }}
                    <template v-if="eduAreaFilter === 0 && p.area_name && p.area_name !== '未分配区域'">
                      · {{ p.area_name }}
                    </template>
                  </small>
                </td>
                <td v-if="colPref.job" data-col="job" data-label="工种">
                  <span class="edu-job-pill">{{ p.job }}</span>
                </td>
                <td v-if="colPref.edu" data-col="edu" data-label="三级教育">
                  <div class="edu-level-pips">
                    <span
                      v-for="lv in p.progress"
                      :key="lv.level"
                      :class="['edu-level-pip', pipClass(lv)]"
                      :title="`${lv.label}：${lv.completed ? '已完成' : lv.passed ? '待签字' : lv.educated ? '待考试' : '待培训'}`"
                    >
                      {{ lv.level }}
                    </span>
                  </div>
                  <small>{{ levelCaption(p) }}</small>
                </td>
                <td v-if="colPref.date" data-col="date" data-label="进场日期" class="edu-mono">
                  {{ formatCompactDate(p.entered_at) }}
                </td>
                <td data-col="actions" class="edu-table-actions-col">
                  <button
                    type="button"
                    class="edu-icon-btn"
                    :aria-label="canEdit ? `编辑${p.name}` : `查看${p.name}`"
                    @click.stop="canEdit ? openEditByRow(p) : openDetail(p.id)"
                  >
                    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                      <circle cx="12" cy="12" r="1" />
                      <circle cx="19" cy="12" r="1" />
                      <circle cx="5" cy="12" r="1" />
                    </svg>
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <!-- Pagination -->
        <div class="edu-pagination">
          <span>
            共 {{ pageData.total }} 位人员
            <template v-if="selectedRowKeys.length > 0"> · 已选 {{ selectedRowKeys.length }} 人</template>
          </span>
          <div>
            <button
              type="button"
              class="edu-btn edu-pager-btn"
              aria-label="上一页"
              :disabled="page <= 1 || loading"
              @click="page--; loadPeople()"
            >
              <ChevronLeft :size="16" />
            </button>
            <span>第 {{ page }} / {{ totalPages }} 页</span>
            <button
              type="button"
              class="edu-btn edu-pager-btn"
              aria-label="下一页"
              :disabled="page >= totalPages || loading"
              @click="page++; loadPeople()"
            >
              <ChevronRight :size="16" />
            </button>
          </div>
        </div>
      </section>

      <p class="edu-page-tip">
        <ShieldCheck :size="14" />
        联系方式在列表中脱敏显示。
      </p>

      <!-- Modals & Drawers -->
      <PersonFormModal
        v-if="canEdit"
        v-model:open="editorOpen"
        :person="editingPerson"
        :organizations="organizations"
        :areas="areaOptions"
        :default-area-id="defaultAreaId"
        auto-open-camera
        @saved="(saved) => { loadPeople(); openDetail(saved.id); }"
        @open-existing="openDetail"
      />

      <PersonDetailDrawer
        v-model:open="detailOpen"
        :person-id="detailPersonId"
        :organizations="organizations"
        :areas="areaOptions"
        :default-area-id="defaultAreaId"
        :is-manager="canEdit"
        @edit="(p) => { detailOpen = false; editingPerson = p; editorOpen = true; }"
        @changed="loadPeople"
        @open-invite="(invite, name) => {
          qrKind = 'worker';
          qrTargetPersonId = detailPersonId ?? undefined;
          qrTitle = `${name} · 工人学习与考试二维码`;
          qrSubtitle = '工人微信/浏览器扫码即可观看视频、参加考试与手写签字（30 分钟有效）';
          qrUrl = invite.url;
          qrExpires = invite.expires_at;
          qrOpen = true;
        }"
      />

      <!-- Registration QR Config -->
      <EduModal v-model:open="regConfigOpen" title="生成工人自助进场登记码" center-spring swipe-to-close>
        <p class="edu-muted" style="margin: 0 0 14px;">可选定默认归属区域与班组；不选班组则由安全员审核入场档案时手动指派。</p>
        <div v-if="areaOptions.length > 0" class="edu-field">
          <div class="edu-field-control label-raised">
            <select :value="regAreaId ?? ''" @change="regAreaId = ($event.target as HTMLSelectElement).value ? Number(($event.target as HTMLSelectElement).value) : undefined">
              <option value="">{{ defaultAreaId ? '默认归属主区域' : '暂不指定区域' }}</option>
              <option v-for="a in areaOptions" :key="a.id" :value="a.id">{{ a.full_name }}</option>
            </select>
            <label>默认归属区域</label>
          </div>
        </div>
        <div class="edu-field">
          <div class="edu-field-control label-raised">
            <select :value="regTeamId ?? ''" @change="regTeamId = ($event.target as HTMLSelectElement).value ? Number(($event.target as HTMLSelectElement).value) : undefined">
              <option value="">全部班组（暂不指定）</option>
              <option v-for="t in organizations.filter((o) => o.kind === 'team')" :key="t.id" :value="t.id">{{ t.name }}</option>
            </select>
            <label>默认分配班组</label>
          </div>
        </div>
        <div class="edu-form-footer">
          <button type="button" class="edu-btn" @click="regConfigOpen = false">取消</button>
          <button type="button" class="edu-btn primary" @click="generateRegisterQr">生成登记二维码</button>
        </div>
      </EduModal>

      <QrCodeModal
        v-model:open="qrOpen"
        :title="qrTitle"
        :subtitle="qrSubtitle"
        :url="qrUrl"
        :expires-at="qrExpires"
        :loading="qrLoading"
        @regenerate="regenerateQr"
      />

      <!-- Column Visibility Settings -->
      <EduModal v-model:open="colModalOpen" title="花名册显示列" center-spring swipe-to-close>
        <p class="edu-muted" style="margin: 0 0 12px;">
          人员姓名、勾选和操作固定显示。其他列可按工作习惯调整，导出仍包含完整字段。
        </p>
        <div style="display: flex; flex-direction: column; gap: 10px;">
          <label style="display: flex; align-items: center; justify-content: space-between; padding: 10px 12px; border: 1px solid var(--edu-line); border-radius: 9px; cursor: pointer;">
            <span>所属单位 / 班组</span>
            <input v-model="colPref.org" type="checkbox" @change="saveColPref" />
          </label>
          <label style="display: flex; align-items: center; justify-content: space-between; padding: 10px 12px; border: 1px solid var(--edu-line); border-radius: 9px; cursor: pointer;">
            <span>工种</span>
            <input v-model="colPref.job" type="checkbox" @change="saveColPref" />
          </label>
          <label style="display: flex; align-items: center; justify-content: space-between; padding: 10px 12px; border: 1px solid var(--edu-line); border-radius: 9px; cursor: pointer;">
            <span>三级教育</span>
            <input v-model="colPref.edu" type="checkbox" @change="saveColPref" />
          </label>
          <label style="display: flex; align-items: center; justify-content: space-between; padding: 10px 12px; border: 1px solid var(--edu-line); border-radius: 9px; cursor: pointer;">
            <span>进场日期</span>
            <input v-model="colPref.date" type="checkbox" @change="saveColPref" />
          </label>
        </div>
        <div class="edu-form-footer">
          <button type="button" class="edu-btn" @click="colPref = { ...defaultCols }; saveColPref()">恢复默认</button>
          <button type="button" class="edu-btn primary" @click="colModalOpen = false">完成</button>
        </div>
      </EduModal>

      <!-- Batch Delete Confirm -->
      <EduModal v-model:open="deleteConfirmOpen" title="确认删除人员" center-spring swipe-to-close :close-disabled="batchBusy">
        <div class="edu-delete-confirm-box">
          <span class="edu-delete-confirm-icon" aria-hidden="true">
            <Trash2 :size="20" />
          </span>
          <div>
            <strong>确定删除已选中的 {{ selectedRowKeys.length }} 位人员？</strong>
            <p v-if="selectedNames.length > 0" class="edu-delete-confirm-names">
              {{ selectedNames.slice(0, 4).join('、') }}
              <template v-if="selectedRowKeys.length > Math.min(4, selectedNames.length)">
                等 {{ selectedRowKeys.length }} 人
              </template>
            </p>
            <p class="edu-delete-confirm-note">
              删除后将同时清理对应进场记录、三级教育记录、考试成绩、签字与证件附件，操作不可撤销。
            </p>
          </div>
        </div>
        <div class="edu-form-footer" style="border-top: 0;">
          <button type="button" class="edu-btn" :disabled="batchBusy" @click="deleteConfirmOpen = false">取消</button>
          <button type="button" class="edu-btn danger-solid" :disabled="batchBusy" @click="batchDelete">
            <Trash2 :size="14" />
            <span>{{ batchBusy ? '正在删除…' : '确认删除' }}</span>
          </button>
        </div>
      </EduModal>

      <!-- Excel Import Modal -->
      <EduModal v-model:open="importOpen" title="Excel 批量导入工地人员" wide frosted-sheet swipe-to-close>
        <p class="edu-muted" style="margin: 0 0 12px;">
          支持 .xlsx。第一行表头请包含：姓名、身份证号（设为文本防科学计数法），可选：民族、联系电话、常住地址、文化程度、工种、备注。
        </p>

        <div v-if="areaOptions.length > 0" class="edu-field">
          <div class="edu-field-control label-raised">
            <select :value="importAreaId ?? ''" @change="importAreaId = ($event.target as HTMLSelectElement).value ? Number(($event.target as HTMLSelectElement).value) : undefined">
              <option value="">{{ defaultAreaId ? '默认归属主区域' : '暂不指定区域' }}</option>
              <option v-for="a in areaOptions" :key="a.id" :value="a.id">{{ a.full_name }}</option>
            </select>
            <label>默认归属区域</label>
          </div>
        </div>

        <div class="edu-form-grid">
          <div class="edu-field">
            <div class="edu-field-control label-raised">
              <select :value="importCompanyId ?? ''" @change="importCompanyId = ($event.target as HTMLSelectElement).value ? Number(($event.target as HTMLSelectElement).value) : undefined; importTeamId = undefined">
                <option value="">暂不指定单位</option>
                <option v-for="c in companies" :key="c.id" :value="c.id">{{ c.name }}</option>
              </select>
              <label>默认分配参建单位</label>
            </div>
          </div>
          <div class="edu-field">
            <div class="edu-field-control label-raised">
              <select :value="importTeamId ?? ''" @change="importTeamId = ($event.target as HTMLSelectElement).value ? Number(($event.target as HTMLSelectElement).value) : undefined">
                <option value="">暂不指定班组</option>
                <option v-for="t in importTeams" :key="t.id" :value="t.id">{{ t.name }}</option>
              </select>
              <label>默认分配班组</label>
            </div>
          </div>
        </div>

        <label class="edu-upload-zone" style="margin: 8px 0 14px;">
          <ArrowUpToLine :size="26" style="color: var(--edu-primary); margin-bottom: 8px;" />
          <strong style="font-size: 13.5px;">{{ importUploading ? '正在解析 Excel 文件…' : '点击选择 .xlsx 花名册文件' }}</strong>
          <span class="edu-muted">最多支持 5000 行 · 单文件不超过 8MB</span>
          <input
            type="file"
            accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            :disabled="importUploading"
            @change="onImportFile"
          />
        </label>

        <template v-if="importPreview">
          <div style="font-size: 13px; margin-bottom: 10px;">
            共解析 <strong>{{ importPreview.total }}</strong> 行，其中有效可导入
            <strong style="color: var(--edu-success);">{{ importPreview.valid }}</strong> 行（错误行将自动跳过）：
          </div>
          <div style="max-height: 240px; overflow: auto; border: 1px solid var(--edu-line); border-radius: 10px;">
            <table style="width: 100%; border-collapse: collapse; font-size: 12px; text-align: left;">
              <thead>
                <tr style="background: var(--edu-surface-alt);">
                  <th style="padding: 8px 12px; border-bottom: 1px solid var(--edu-line);">行号</th>
                  <th style="padding: 8px 12px; border-bottom: 1px solid var(--edu-line);">姓名</th>
                  <th style="padding: 8px 12px; border-bottom: 1px solid var(--edu-line);">身份证尾号</th>
                  <th style="padding: 8px 12px; border-bottom: 1px solid var(--edu-line);">检查结果</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="r in importPreview.rows" :key="r.row">
                  <td style="padding: 7px 12px; border-bottom: 1px solid var(--edu-line);">{{ r.row }}</td>
                  <td style="padding: 7px 12px; border-bottom: 1px solid var(--edu-line);">{{ r.name || '未填' }}</td>
                  <td class="edu-mono" style="padding: 7px 12px; border-bottom: 1px solid var(--edu-line);">{{ r.id_masked }}</td>
                  <td style="padding: 7px 12px; border-bottom: 1px solid var(--edu-line);">
                    <span :class="['edu-badge', r.error ? 'red' : 'green']">{{ r.error || '就绪' }}</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div class="edu-form-footer">
            <button type="button" class="edu-btn" @click="importPreview = null">重新上传</button>
            <button
              type="button"
              class="edu-btn primary"
              :disabled="importPreview.valid === 0 || importConfirming"
              @click="confirmImport"
            >
              {{ importConfirming ? '导入中…' : `确认导入 ${importPreview.valid} 人` }}
            </button>
          </div>
        </template>
      </EduModal>
    </div>
  </div>
</template>
