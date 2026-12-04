<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { RouterLink } from 'vue-router';
import { message } from 'ant-design-vue';
import {
  ArrowUpToLine,
  BookOpenText,
  ClipboardCheck,
  Download,
  RefreshCw,
  Search,
  ShieldCheck,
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
  formatEduDate,
  syncEduAreaFilterWithContext,
  triggerEduDownload,
  type EduArchive,
  type EduAreaContext,
  type EduPersonOption,
} from '#/api/edu';
import EduModal from './components/EduModal.vue';
import './edu-system.css';

const userStore = useUserStore();
const loading = ref(false);
const errorText = ref('');
const exportBusy = ref('');
const archives = ref<EduArchive[]>([]);
const peopleOptions = ref<EduPersonOption[]>([]);
const areaContext = ref<EduAreaContext | null>(null);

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

// Multi-person picker modal
const pickerOpen = ref(false);
const pickerKind = ref<'person-pdf' | 'person-zip'>('person-pdf');
const pickerIds = ref<number[]>([]);
const pickerSearch = ref('');

const filteredPickerPeople = computed(() => {
  const kw = pickerSearch.value.trim();
  if (!kw) return peopleOptions.value;
  return peopleOptions.value.filter(
    (p) => p.name.includes(kw) || p.company.includes(kw) || p.team.includes(kw) || p.job.includes(kw),
  );
});

function kindLabel(k: string): string {
  const map: Record<string, string> = {
    roster: '花名册 Excel',
    'person-pdf': '教育档案 PDF',
    'person-zip': '一人一档 ZIP',
    exam: '考试试卷 PDF',
    event: '培训记录 Word',
  };
  return map[k] || k;
}

async function loadAll() {
  loading.value = true;
  errorText.value = '';
  try {
    const areas = await fetchEduAreas();
    areaContext.value = areas;
    const activeArea = syncEduAreaFilterWithContext(areas);
    const qs = activeArea !== 0 ? `?area_id=${activeArea}` : '';
    const [arch, pOpts] = await Promise.all([
      eduGet<EduArchive[]>(`/archives${qs}`),
      canEdit.value ? eduGet<{ items: EduPersonOption[] }>(`/people-options${qs}`).catch(() => ({ items: [] })) : Promise.resolve({ items: [] }),
    ]);
    archives.value = arch;
    peopleOptions.value = pOpts.items;
  } catch (err: any) {
    errorText.value = err?.message || '档案列表加载失败';
  } finally {
    loading.value = false;
  }
}

onMounted(loadAll);

async function runExport(kind: 'roster' | 'person-pdf' | 'person-zip', ids: number[] = []) {
  if ((kind === 'person-pdf' || kind === 'person-zip') && !ids.length) {
    message.warning('请至少选择一名人员');
    return;
  }
  exportBusy.value = kind;
  try {
    const out = await eduPost<{ url: string; name: string }>('/exports', {
      kind,
      person_ids: ids,
      area_id: eduAreaFilter.value !== 0 ? eduAreaFilter.value : defaultAreaId.value,
    });
    triggerEduDownload(out.url, out.name);
    message.success('档案文件已生成并归档');
    pickerOpen.value = false;
    await loadAll();
  } catch (err: any) {
    message.error(err?.message || '导出失败');
  } finally {
    exportBusy.value = '';
  }
}

function openPicker(kind: 'person-pdf' | 'person-zip') {
  pickerKind.value = kind;
  pickerIds.value = [];
  pickerSearch.value = '';
  pickerOpen.value = true;
}

function togglePickerId(id: number, checked: boolean) {
  if (checked) {
    if (!pickerIds.value.includes(id)) pickerIds.value.push(id);
  } else {
    pickerIds.value = pickerIds.value.filter((x) => x !== id);
  }
}

function selectAllFilteredPicker() {
  const merged = new Set([...pickerIds.value, ...filteredPickerPeople.value.map((p) => p.id)]);
  pickerIds.value = [...merged];
}
</script>

<template>
  <div class="edu-scope">
    <div class="edu-page-shell">
      <header class="edu-page-head">
        <div>
          <span class="edu-eyebrow">ARCHIVES &amp; EXPORTS</span>
          <h1>档案与导出中心</h1>
          <p>按住建实名制标准一键生成花名册 Excel、三级安全教育档案卡 PDF 及一人一档完整资料包</p>
          <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-top: 6px;">
            <span v-if="areaScopeLabel" class="edu-badge blue">区域：{{ areaScopeLabel }}</span>
            <span v-if="!canEdit" class="edu-badge amber">只读查看模式</span>
          </div>
        </div>
        <div class="edu-page-actions">
          <button type="button" class="edu-btn" :disabled="loading" @click="loadAll">
            <RefreshCw :size="14" :class="{ 'edu-spin': loading }" /> 刷新记录
          </button>
        </div>
      </header>

      <div v-if="errorText" class="edu-banner error">{{ errorText }}</div>

      <aside
        v-if="isUnboundNonAdmin"
        class="edu-archive-note"
        style="margin-bottom: 14px; border-color: rgba(245, 158, 11, 0.38); background: rgba(245, 158, 11, 0.08);"
      >
        <ShieldCheck :size="18" style="color: #d97706; flex-shrink: 0; margin-top: 2px;" />
        <div>
          <strong style="display: block; color: var(--edu-ink); font-size: 13px;">尚未绑定所属区域</strong>
          <p style="margin: 3px 0 0;">当前账号暂未绑定负责区域，无法查看其他区域的导出归档记录。</p>
        </div>
      </aside>

      <!-- 4 Export Template Cards -->
      <section v-if="canEdit" class="edu-document-templates">
        <article class="edu-document-template">
          <div class="edu-document-template-top">
            <span class="edu-document-icon"><Users :size="22" /></span>
            <span class="edu-badge blue">XLSX</span>
          </div>
          <h2 style="margin: 0; font-size: 16px;">人员实名花名册</h2>
          <p class="edu-muted" style="margin: 0; flex: 1; line-height: 1.55;">
            导出全体在场/退场人员清单、单位班组、工种及三级安全教育完成情况汇总表。
          </p>
          <button
            type="button"
            class="edu-btn primary sm"
            style="margin-top: 8px; align-self: flex-start;"
            :disabled="Boolean(exportBusy)"
            @click="runExport('roster')"
          >
            <Download :size="13" /> {{ exportBusy === 'roster' ? '正在生成…' : '立即导出 Excel' }}
          </button>
        </article>

        <article class="edu-document-template">
          <div class="edu-document-template-top">
            <span class="edu-document-icon"><ShieldCheck :size="22" /></span>
            <span class="edu-badge green">PDF</span>
          </div>
          <h2 style="margin: 0; font-size: 16px;">三级安全教育登记表</h2>
          <p class="edu-muted" style="margin: 0; flex: 1; line-height: 1.55;">
            生成单人或多人合并的标准三级安全教育档案卡 PDF，含身份证、成绩与手写签名。
          </p>
          <button
            type="button"
            class="edu-btn primary sm"
            style="margin-top: 8px; align-self: flex-start;"
            :disabled="Boolean(exportBusy)"
            @click="openPicker('person-pdf')"
          >
            <Download :size="13" /> 选择人员导出 PDF
          </button>
        </article>

        <article class="edu-document-template">
          <div class="edu-document-template-top">
            <span class="edu-document-icon"><ArrowUpToLine :size="22" /></span>
            <span class="edu-badge amber">ZIP</span>
          </div>
          <h2 style="margin: 0; font-size: 16px;">一人一档完整资料包</h2>
          <p class="edu-muted" style="margin: 0; flex: 1; line-height: 1.55;">
            打包教育卡 PDF、考核答卷 PDF、个人资质证书扫描件与电子签名原图用于迎检归档。
          </p>
          <button
            type="button"
            class="edu-btn primary sm"
            style="margin-top: 8px; align-self: flex-start;"
            :disabled="Boolean(exportBusy)"
            @click="openPicker('person-zip')"
          >
            <Download :size="13" /> 选择人员打包 ZIP
          </button>
        </article>

        <article class="edu-document-template">
          <div class="edu-document-template-top">
            <span class="edu-document-icon"><ClipboardCheck :size="22" /></span>
            <span class="edu-badge">DOCX / EXAM</span>
          </div>
          <h2 style="margin: 0; font-size: 16px;">考卷与培训签到导出</h2>
          <p class="edu-muted" style="margin: 0; flex: 1; line-height: 1.55;">
            单次在线考试答卷 PDF 在成绩详情中导出；现场培训签到表 Word 在培训场次中生成。
          </p>
          <div style="display: flex; gap: 6px; margin-top: 8px; flex-wrap: wrap;">
            <RouterLink class="edu-btn sm" to="/edu/exams">考卷导出</RouterLink>
            <RouterLink class="edu-btn sm" to="/edu/training?tab=events">签到记录</RouterLink>
          </div>
        </article>
      </section>

      <aside v-else class="edu-archive-note" style="margin-bottom: 14px;">
        <ShieldCheck :size="18" style="color: var(--edu-primary); flex-shrink: 0; margin-top: 2px;" />
        <div>
          <strong style="display: block; color: var(--edu-ink); font-size: 13px;">只读查看权限说明</strong>
          <p style="margin: 3px 0 0;">您可查看并下载所属区域已生成的安全教育档案；生成或重新打包导出仅限安全员、项目经理及管理员操作。</p>
        </div>
      </aside>

      <!-- Recent Archives Panel -->
      <section class="edu-panel">
        <header class="edu-panel-head">
          <div>
            <h2>历史归档导出记录 ({{ archives.length }})</h2>
            <p>所有在模块内导出的花名册、教育卡 PDF 与归档 ZIP 包均会保留可追溯下载记录</p>
          </div>
        </header>

        <div v-if="loading && !archives.length" class="edu-loading">正在加载导出记录…</div>
        <div v-else-if="!archives.length" class="edu-empty">
          <span class="edu-empty-icon"><BookOpenText :size="24" /></span>
          <h3>暂无导出归档记录</h3>
          <p>点击上方任一资料模板卡片即可生成标准迎检档案文件。</p>
        </div>
        <div v-else class="edu-archive-list">
          <div v-for="item in archives" :key="item.id" class="edu-archive-item">
            <span class="edu-document-icon" style="width: 40px; height: 42px;"><Download :size="18" /></span>
            <div style="flex: 1; min-width: 180px;">
              <strong style="display: block; font-size: 13.5px;">{{ item.name }}</strong>
              <div style="display: flex; align-items: center; gap: 8px; margin-top: 4px; flex-wrap: wrap;">
                <span class="edu-badge blue">{{ kindLabel(item.kind) }}</span>
                <span v-if="item.area_name" class="edu-badge green">{{ item.area_name }}</span>
                <span class="edu-muted">{{ formatEduDate(item.created_at, true) }}</span>
              </div>
            </div>
            <button
              type="button"
              class="edu-btn sm"
              @click="triggerEduDownload(eduAssetUrl(item.asset_id, { download: true }), item.name)"
            >
              <Download :size="13" /> 下载文件
            </button>
          </div>
        </div>
      </section>

      <aside class="edu-archive-note">
        <ShieldCheck :size="18" style="color: var(--edu-primary); flex-shrink: 0; margin-top: 2px;" />
        <div>
          <strong style="display: block; color: var(--edu-ink); font-size: 13px;">电子签字与完整资料核验提示</strong>
          <p style="margin: 4px 0 0; line-height: 1.6;">
            导出的三级安全教育卡及一人一档 ZIP 均实时读取工友在场期间通过的三级培训学时、考试答卷与本人手写签字；历史迁移系统数据独立留存。
          </p>
        </div>
      </aside>

      <!-- Multi-person Picker Modal -->
      <EduModal
        v-model:open="pickerOpen"
        :title="pickerKind === 'person-pdf' ? '选择导出教育档案 PDF 的人员' : '选择打包一人一档 ZIP 的人员'"
        eyebrow="EXPORT PICKER"
        wide
        frosted-sheet
        swipe-to-close
        :close-disabled="Boolean(exportBusy)"
      >
        <div style="display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 12px; flex-wrap: wrap;">
          <label class="edu-search-field" style="max-width: 340px;">
            <Search :size="14" />
            <input v-model="pickerSearch" type="search" placeholder="搜索姓名、单位、班组或工种…" />
            <button v-if="pickerSearch" type="button" class="edu-icon-btn" style="width: 24px; height: 24px; min-width: 24px; border: 0;" @click="pickerSearch = ''">
              <X :size="13" />
            </button>
          </label>
          <div style="display: flex; gap: 8px; align-items: center;">
            <span class="edu-muted">已选 {{ pickerIds.length }} 人</span>
            <button type="button" class="edu-btn sm" @click="selectAllFilteredPicker">全选当前列表</button>
            <button v-if="pickerIds.length" type="button" class="edu-btn sm ghost" @click="pickerIds = []">清空</button>
          </div>
        </div>

        <div style="max-height: 300px; overflow: auto; border: 1px solid var(--edu-line); border-radius: 11px; padding: 8px; display: grid; grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); gap: 8px;">
          <label
            v-for="p in filteredPickerPeople"
            :key="p.id"
            style="display: flex; align-items: center; gap: 8px; padding: 8px 10px; border-radius: 9px; border: 1px solid var(--edu-line); cursor: pointer; font-size: 12.5px;"
            :style="{ background: pickerIds.includes(p.id) ? 'var(--edu-soft-primary)' : 'var(--edu-surface)' }"
          >
            <input
              type="checkbox"
              :checked="pickerIds.includes(p.id)"
              style="accent-color: var(--edu-primary);"
              @change="togglePickerId(p.id, ($event.target as HTMLInputElement).checked)"
            />
            <div style="min-width: 0;">
              <strong style="display: block;">{{ p.name }}</strong>
              <small class="edu-muted">{{ p.company }} · {{ p.team }} · {{ p.job }}</small>
            </div>
          </label>
        </div>

        <div class="edu-form-footer">
          <button type="button" class="edu-btn" @click="pickerOpen = false">取消</button>
          <button
            type="button"
            class="edu-btn primary"
            :disabled="!pickerIds.length || Boolean(exportBusy)"
            @click="runExport(pickerKind, pickerIds)"
          >
            <Download :size="14" /> {{ exportBusy ? '正在打包生成…' : `确认导出 (${pickerIds.length} 人)` }}
          </button>
        </div>
      </EduModal>
    </div>
  </div>
</template>
