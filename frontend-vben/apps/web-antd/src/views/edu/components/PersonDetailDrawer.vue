<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { message } from 'ant-design-vue';
import { BookOpenText, Camera, Download, ExternalLink, Eye, LoaderCircle, RefreshCw, ShieldCheck, SquarePen, Trash2, Users } from '@vben/icons';
import {
  EDU_LEVELS,
  JOB_TYPES,
  compressPhotoToLimit,
  eduAssetUrl,
  eduDel,
  eduGet,
  eduPost,
  eduUploadWithProgress,
  formatBytes,
  formatEduDate,
  triggerEduDownload,
  type EduAreaOption,
  type EduAttempt,
  type EduInvite,
  type EduOrganization,
  type EduPersonDetail,
} from '#/api/edu';
import EduImageLightbox from './EduImageLightbox.vue';
import EduModal from './EduModal.vue';
import EduSlidingTabs from './EduSlidingTabs.vue';
import QuickCameraModal from './QuickCameraModal.vue';

const props = withDefaults(
  defineProps<{
    open: boolean;
    personId: number | null;
    organizations: EduOrganization[];
    isManager: boolean;
    areas?: EduAreaOption[];
    defaultAreaId?: number | null;
  }>(),
  {
    areas: () => [],
    defaultAreaId: null,
  },
);

const emit = defineEmits<{
  (e: 'update:open', value: boolean): void;
  (e: 'edit', person: EduPersonDetail): void;
  (e: 'changed'): void;
  (e: 'openInvite', invite: EduInvite, personName: string): void;
}>();

const loading = ref(false);
const errorText = ref('');
const detail = ref<EduPersonDetail | null>(null);
const busyAction = ref(false);
const activeTab = ref<'overview' | 'levels' | 'medical' | 'certs' | 'history'>('overview');
const medicalCamOpen = ref(false);
const medicalUploading = ref(false);
const expandedLevel = ref<number | null>(null);
const attemptDetailsMap = ref<Record<string, { loading: boolean; error: string; data: EduAttempt | null }>>({});
const QUESTION_KIND_LABELS: Record<string, string> = {
  judge: '判断题',
  single: '单选题',
  multiple: '多选题',
  blank: '填空题',
};

function formatMonthDay(value?: string | null): string {
  if (!value) return '—';
  const normalized = /Z$|[+-]\d{2}:?\d{2}$/.test(value) ? value : `${value}Z`;
  const parsed = new Date(normalized);
  if (Number.isNaN(parsed.getTime())) return '—';
  const cn = new Date(parsed.getTime() + 8 * 3600_000);
  return `${cn.getUTCMonth() + 1}月${cn.getUTCDate()}日`;
}

const entryHistoryItems = computed(() => {
  const list = detail.value?.enrollments || [];
  return list.map((item, idx) => {
    const prev = idx > 0 ? list[idx - 1] : null;
    const isTransfer =
      idx > 0 &&
      (item.source === 'transfer' ||
        (prev != null && item.area_id != null && prev.area_id != null && item.area_id !== prev.area_id));
    const dateText = formatMonthDay(item.entered_at);
    return {
      id: item.id,
      text: isTransfer ? `${dateText}转至${item.area_name || '新区域'}` : `${dateText}入场`,
      isTransfer,
    };
  });
});

function attemptsForLevel(level: number) {
  const p = detail.value;
  if (!p) return [];
  return (p.exams || [])
    .filter((exam) => exam.enrollment_id === p.enrollment_id && exam.level === level && exam.status === 'submitted')
    .slice()
    .reverse();
}

async function ensureAttemptLoaded(attemptId: string, force = false) {
  const existing = attemptDetailsMap.value[attemptId];
  if (existing && (existing.loading || (existing.data && !force))) return;
  attemptDetailsMap.value[attemptId] = { loading: true, error: '', data: existing?.data || null };
  try {
    const data = await eduGet<EduAttempt>(`/exam/${attemptId}`);
    attemptDetailsMap.value[attemptId] = { loading: false, error: '', data };
  } catch (err: any) {
    attemptDetailsMap.value[attemptId] = {
      loading: false,
      error: err?.message || '读取答题记录失败',
      data: null,
    };
  }
}

function toggleLevel(level: number) {
  if (expandedLevel.value === level) {
    expandedLevel.value = null;
    return;
  }
  expandedLevel.value = level;
  for (const attempt of attemptsForLevel(level)) {
    void ensureAttemptLoaded(attempt.id);
  }
}

// Lightbox
const lightboxOpen = ref(false);
const lightboxSrc = ref('');
const lightboxTitle = ref('');

// Confirmation dialog
const confirmOpen = ref(false);
const confirmTitle = ref('');
const confirmDesc = ref('');
const confirmDanger = ref(false);
let confirmRunner: (() => Promise<void>) | null = null;

// Reentry modal
const reentryOpen = ref(false);
const reentryAreaId = ref<number | undefined>();
const reentryCompanyId = ref<number | undefined>();
const reentryTeamId = ref<number | undefined>();
const reentryJob = ref('普工');

const companies = computed(() =>
  props.organizations.filter((o) => o.kind === 'company').map((o) => ({ label: o.name, value: o.id })),
);
const teams = computed(() =>
  props.organizations
    .filter((o) => o.kind === 'team' && (!reentryCompanyId.value || !o.parent_id || o.parent_id === reentryCompanyId.value))
    .map((o) => ({ label: o.name, value: o.id })),
);

const tabs = computed(() => [
  { key: 'overview', label: '基本资料' },
  { key: 'levels', label: '教育与考核' },
  { key: 'medical', label: '体检报告' },
  { key: 'certs', label: '证件附件', count: detail.value?.certificates.length || undefined },
  { key: 'history', label: '进场历史' },
]);

const medicalReportInfo = computed(() => {
  const d = detail.value;
  if (!d) return null;
  if (d.medical_report) return d.medical_report;
  if (d.medical_asset_id) {
    const found = d.files.find((f) => f.id === d.medical_asset_id);
    if (found) return found;
    return {
      id: d.medical_asset_id,
      name: d.medical_asset_name || `${d.name}-体检报告`,
      mime: d.medical_asset_mime || 'image/jpeg',
      size: 0,
    };
  }
  return null;
});

const isMedicalImage = computed(() => {
  const info = medicalReportInfo.value;
  return Boolean(info && (!info.mime || info.mime.startsWith('image/')));
});

const isMedicalPdf = computed(() => medicalReportInfo.value?.mime === 'application/pdf');

const medicalFormatLabel = computed(() => {
  const m = medicalReportInfo.value?.mime || '';
  if (m === 'application/pdf') return 'PDF 文档';
  if (m.includes('word')) return 'Word 文档';
  if (m.includes('excel') || m.includes('spreadsheetml')) return 'Excel 表格';
  return '体检报告';
});

const basicTraitsText = computed(() => {
  const p = detail.value;
  if (!p) return '—';
  const nation = p.nation ? `${p.nation}族`.replace(/族族$/, '族') : null;
  const parts = [p.gender || null, p.age != null ? `${p.age}岁` : null, nation].filter(Boolean);
  return parts.length ? parts.join(' · ') : '—';
});

function openLightbox(src: string, title: string) {
  if (!src) return;
  lightboxSrc.value = src;
  lightboxTitle.value = title;
  lightboxOpen.value = true;
}

function askConfirm(title: string, desc: string, danger: boolean, fn: () => Promise<void>) {
  confirmTitle.value = title;
  confirmDesc.value = desc;
  confirmDanger.value = danger;
  confirmRunner = fn;
  confirmOpen.value = true;
}

async function runConfirm() {
  if (!confirmRunner || busyAction.value) return;
  busyAction.value = true;
  try {
    await confirmRunner();
    confirmOpen.value = false;
  } finally {
    busyAction.value = false;
  }
}

async function loadDetail() {
  if (!props.personId) return;
  loading.value = true;
  errorText.value = '';
  expandedLevel.value = null;
  attemptDetailsMap.value = {};
  try {
    detail.value = await eduGet<EduPersonDetail>(`/people/${props.personId}`);
  } catch (err: any) {
    errorText.value = err?.message || '读取档案失败';
  } finally {
    loading.value = false;
  }
}

watch(
  () => [props.open, props.personId],
  ([isOpen, pid]) => {
    if (isOpen && pid) {
      activeTab.value = 'overview';
      void loadDetail();
    } else if (!isOpen) {
      detail.value = null;
      medicalCamOpen.value = false;
      expandedLevel.value = null;
      attemptDetailsMap.value = {};
    }
  },
  { immediate: true },
);

async function openWorkerQr() {
  if (!detail.value) return;
  busyAction.value = true;
  try {
    const invite = await eduPost<EduInvite>('/invitations', {
      kind: 'worker',
      person_id: detail.value.id,
    });
    emit('openInvite', invite, detail.value.name);
  } catch (err: any) {
    message.error(err?.message || '生成扫码入口失败');
  } finally {
    busyAction.value = false;
  }
}

async function exitSite() {
  if (!detail.value?.enrollment_id) return;
  await eduPost(`/enrollments/${detail.value.enrollment_id}/exit`);
  message.success('已办理退场，历史记录已保留');
  await loadDetail();
  emit('changed');
}

async function submitReentry() {
  if (!detail.value) return;
  busyAction.value = true;
  try {
    await eduPost(`/people/${detail.value.id}/enroll`, {
      area_id: reentryAreaId.value ?? null,
      company_id: reentryCompanyId.value ?? null,
      team_id: reentryTeamId.value ?? null,
      job: reentryJob.value,
    });
    reentryOpen.value = false;
    message.success('已办理再次进场');
    await loadDetail();
    emit('changed');
  } catch (err: any) {
    message.error(err?.message || '再次进场失败');
  } finally {
    busyAction.value = false;
  }
}

async function deleteCert(certId: number) {
  if (!detail.value) return;
  await eduDel(`/people/${detail.value.id}/certificates/${certId}`);
  message.success('已删除资质证书');
  await loadDetail();
  emit('changed');
}

async function exportArchive(kind: 'person-pdf' | 'person-zip') {
  if (!detail.value) return;
  busyAction.value = true;
  try {
    const out = await eduPost<{ url: string; name: string }>('/exports', {
      kind,
      person_ids: [detail.value.id],
    });
    triggerEduDownload(out.url, out.name);
    message.success('资料已生成');
  } catch (err: any) {
    message.error(err?.message || '导出失败');
  } finally {
    busyAction.value = false;
  }
}

async function onMedicalUpload(file: File) {
  if (!detail.value) return;
  medicalUploading.value = true;
  try {
    const isImage = file.type.startsWith('image/') || /\.(jpe?g|png|webp|bmp|gif)$/i.test(file.name);
    const payload: Blob = isImage ? await compressPhotoToLimit(file, 800 * 1024, [1600, 1280]) : file;
    await eduUploadWithProgress(
      payload,
      'medical_report',
      undefined,
      detail.value.id,
      file.name || (isImage ? 'medical-report.jpg' : '体检报告'),
    );
    message.success(isImage ? '体检报告已拍照保存' : '体检报告文档已保存');
    await loadDetail();
    emit('changed');
  } catch (err: any) {
    message.error(err?.message || '体检报告保存失败');
  } finally {
    medicalUploading.value = false;
  }
}

function previewCurrentMedical() {
  if (!detail.value?.medical_asset_id) return;
  if (isMedicalImage.value) {
    openLightbox(eduAssetUrl(detail.value.medical_asset_id), `${detail.value.name} - 体检报告`);
    return;
  }
  if (isMedicalPdf.value) {
    window.open(eduAssetUrl(detail.value.medical_asset_id), '_blank', 'noopener');
    return;
  }
  triggerEduDownload(
    eduAssetUrl(detail.value.medical_asset_id, { download: true }),
    medicalReportInfo.value?.name || `${detail.value.name}-体检报告`,
  );
}
</script>

<template>
  <EduModal
    :open="open"
    title="人员档案"
    drawer
    frosted-sheet
    swipe-to-close
    @update:open="emit('update:open', $event)"
  >
    <div v-if="loading" class="edu-loading">
      <LoaderCircle :size="20" class="edu-spin" />
      <span>正在读取人员档案…</span>
    </div>

    <div v-else-if="errorText" class="edu-form-error">{{ errorText }}</div>

    <div v-else-if="detail">
      <!-- Top Portrait Profile Header (1:1 People.tsx PersonDrawer) -->
      <div class="edu-person-profile">
        <button
          type="button"
          class="edu-avatar portrait"
          :style="{ cursor: detail.photo_id ? 'zoom-in' : 'default' }"
          aria-label="查看人员头像大图"
          @click="detail.photo_id && openLightbox(eduAssetUrl(detail.photo_id), `${detail.name} 照片`)"
        >
          <img v-if="detail.photo_id" :src="eduAssetUrl(detail.photo_id, { thumbnail: 320 })" :alt="detail.name" />
          <span v-else>{{ detail.name.slice(-2) }}</span>
        </button>

        <div class="edu-person-profile-meta">
          <h3>
            <span>{{ detail.name }}</span>
            <span :class="['edu-badge', detail.status === 'active' ? 'green' : '']">
              {{ detail.status === 'active' ? '在场' : '已退场' }}
            </span>
          </h3>
          <p>{{ detail.job }} · {{ detail.company || '未分配单位' }}</p>
          <span class="edu-mono edu-muted" style="font-size: 11px;">{{ detail.code }}</span>
        </div>

        <button v-if="isManager" type="button" class="edu-btn sm" @click="emit('edit', detail)">
          <SquarePen :size="13" /> 编辑档案
        </button>
      </div>

      <!-- Full-Width Sliding Tab Bar -->
      <EduSlidingTabs
        v-model:value="activeTab"
        class-name="edu-detail-tabs"
        :items="tabs"
        aria-label="档案分类"
      />

      <!-- Tab 1: Basic Profile (3 Structured Card Groups + ID Card Preview + Action Grid) -->
      <template v-if="activeTab === 'overview'">
        <div class="edu-profile-sections">
          <section class="edu-profile-section">
            <h4 class="edu-profile-section-title">身份与联系</h4>
            <div class="edu-profile-kv-grid">
              <div class="edu-profile-kv is-wide">
                <span>身份证号</span>
                <strong class="edu-mono">{{ detail.id_card || detail.id_masked || '—' }}</strong>
              </div>
              <div class="edu-profile-kv">
                <span>联系电话</span>
                <strong>
                  <a v-if="detail.phone" class="edu-profile-tel-link edu-mono" :href="`tel:${detail.phone}`">
                    {{ detail.phone }}
                  </a>
                  <template v-else>—</template>
                </strong>
              </div>
              <div class="edu-profile-kv">
                <span>基本特征</span>
                <strong>{{ basicTraitsText }}</strong>
              </div>
              <div class="edu-profile-kv">
                <span>文化程度</span>
                <strong>{{ detail.education || '—' }}</strong>
              </div>
            </div>
          </section>

          <section class="edu-profile-section">
            <h4 class="edu-profile-section-title">岗位与进场</h4>
            <div class="edu-profile-kv-grid">
              <div class="edu-profile-kv is-wide">
                <span>所属区域</span>
                <strong>{{ detail.area_name || '未分配区域' }}</strong>
              </div>
              <div class="edu-profile-kv">
                <span>所属单位</span>
                <strong>{{ detail.company || '未分配单位' }}</strong>
              </div>
              <div class="edu-profile-kv">
                <span>所属班组</span>
                <strong>{{ detail.team || '未分配班组' }}</strong>
              </div>
              <div class="edu-profile-kv">
                <span>当前工种</span>
                <strong>{{ detail.job || '—' }}</strong>
              </div>
              <div class="edu-profile-kv">
                <span>进场时间</span>
                <strong class="edu-mono">{{ formatEduDate(detail.entered_at, true) }}</strong>
              </div>
            </div>
          </section>

          <section class="edu-profile-section">
            <h4 class="edu-profile-section-title">联系地址</h4>
            <div class="edu-profile-kv-grid">
              <div class="edu-profile-kv is-wide">
                <span>常住地址</span>
                <strong>{{ detail.address || '未填写' }}</strong>
              </div>
            </div>
          </section>
        </div>

        <div v-if="detail.id_asset_id" class="edu-id-preview">
          <h3>身份证资料</h3>
          <button
            type="button"
            class="edu-id-preview-trigger"
            aria-label="查看身份证大图"
            @click="openLightbox(eduAssetUrl(detail.id_asset_id!), '身份证资料')"
          >
            <img :src="eduAssetUrl(detail.id_asset_id, { thumbnail: 960 })" alt="身份证资料" />
          </button>
        </div>

        <div class="edu-detail-action-grid">
          <button
            v-if="isManager && detail.status === 'active'"
            type="button"
            class="edu-btn sm"
            :disabled="busyAction"
            @click="askConfirm('办理退场', `确定为 ${detail.name} 办理退场吗？历史教育和考试记录将保留。`, true, exitSite)"
          >
            办理退场
          </button>
          <button
            v-else-if="isManager"
            type="button"
            class="edu-btn sm"
            @click="
              reentryAreaId = detail.area_id ?? props.defaultAreaId ?? (props.areas.length === 1 ? props.areas[0]?.id : undefined);
              reentryCompanyId = detail.company_id ?? undefined;
              reentryTeamId = detail.team_id ?? undefined;
              reentryJob = detail.job || '普工';
              reentryOpen = true;
            "
          >
            <RefreshCw :size="14" /> 再次进场
          </button>
          <button
            v-if="isManager"
            type="button"
            class="edu-btn sm"
            :disabled="busyAction"
            @click="openWorkerQr"
          >
            二维码考试入口
          </button>
        </div>
      </template>

      <!-- Tab 2: Three-Level Education -->
      <template v-else-if="activeTab === 'levels'">
        <div class="edu-person-levels">
          <div v-for="lv in detail.progress" :key="lv.level" class="edu-person-level">
            <div :class="['edu-level-symbol', { complete: lv.completed }]">
              <ShieldCheck v-if="lv.completed" :size="18" />
              <span v-else>{{ String(lv.level).padStart(2, '0') }}</span>
            </div>
            <div style="flex: 1; min-width: 0;">
              <div style="display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap;">
                <button
                  type="button"
                  class="edu-person-level-toggle"
                  :aria-expanded="expandedLevel === lv.level"
                  :aria-controls="`person-level-answers-${lv.level}`"
                  @click="toggleLevel(lv.level)"
                >
                  <span>{{ lv.label || EDU_LEVELS[lv.level - 1] }}</span>
                  <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                    <path d="m6 9 6 6 6-6" />
                  </svg>
                </button>
                <span :class="['edu-badge', lv.completed ? 'green' : lv.passed ? 'blue' : '']">
                  {{ lv.completed ? '已完成' : lv.passed ? '待本人签字' : lv.educated ? '待考核' : '待培训' }}
                </span>
              </div>
              <p class="edu-muted" style="margin: 5px 0 0; font-size: 11.5px;">
                考核 {{ lv.score !== null ? `${lv.score} 分` : '未完成' }} ·
                {{ lv.signed ? '已签字' : '待签字' }}
              </p>

              <div v-if="(lv.can_exam && isManager) || (lv.passed && !lv.signed && isManager)" class="edu-level-actions">
                <button
                  v-if="lv.can_exam && isManager"
                  type="button"
                  class="edu-btn sm"
                  :disabled="busyAction"
                  @click="openWorkerQr"
                >
                  二维码考试入口
                </button>
                <button
                  v-if="lv.passed && !lv.signed && isManager"
                  type="button"
                  class="edu-btn sm"
                  :disabled="busyAction"
                  @click="openWorkerQr"
                >
                  生成本人签字入口
                </button>
              </div>

              <div v-if="lv.signature_asset" style="display: flex; align-items: center; gap: 10px; margin-top: 10px; flex-wrap: wrap;">
                <button
                  type="button"
                  style="border: 1px solid var(--edu-line); border-radius: 7px; background: #fff; padding: 3px 8px; cursor: zoom-in;"
                  @click="openLightbox(eduAssetUrl(lv.signature_asset!), `${detail.name} - ${EDU_LEVELS[lv.level - 1]}签字`)"
                >
                  <img :src="eduAssetUrl(lv.signature_asset, { thumbnail: 320 })" alt="本人签字" style="height: 38px; object-fit: contain;" />
                </button>
              </div>

              <div v-if="expandedLevel === lv.level" :id="`person-level-answers-${lv.level}`">
                <p v-if="!attemptsForLevel(lv.level).length" class="edu-muted edu-level-answer-empty">本级暂无已交卷的答题记录。</p>
                <div v-else class="edu-level-answer-history">
                  <section v-for="(attempt, idx) in attemptsForLevel(lv.level)" :key="attempt.id" class="edu-person-exam-answers">
                    <h4>第 {{ idx + 1 }} 次考试 · {{ attempt.score ?? '—' }} 分 · {{ attempt.passed ? '合格' : '未合格' }}</h4>
                    <p v-if="attempt.submitted_at" class="edu-muted">交卷时间：{{ formatEduDate(attempt.submitted_at, true) }}</p>
                    <p v-if="attemptDetailsMap[attempt.id]?.loading" class="edu-muted">正在加载答题记录…</p>
                    <div v-else-if="attemptDetailsMap[attempt.id]?.error" class="edu-form-error" style="margin-top: 8px;">
                      <span>{{ attemptDetailsMap[attempt.id]?.error }}</span>
                      <button type="button" class="edu-btn sm" style="margin-left: 8px;" @click="ensureAttemptLoaded(attempt.id, true)">重试</button>
                    </div>
                    <template v-else-if="attemptDetailsMap[attempt.id]?.data">
                      <article
                        v-for="(question, qIdx) in attemptDetailsMap[attempt.id]?.data?.details || []"
                        :key="question.id"
                        class="edu-person-answer-question"
                      >
                        <strong>第 {{ qIdx + 1 }} 题（{{ QUESTION_KIND_LABELS[question.kind] || '题目' }}）{{ question.prompt }}</strong>
                        <div v-if="question.kind === 'judge' && !question.options?.length" class="edu-person-answer-options">
                          <span>对</span>
                          <span>错</span>
                        </div>
                        <div v-else-if="question.options?.length" class="edu-person-answer-options">
                          <span v-for="(option, optIdx) in question.options" :key="optIdx">
                            {{ String.fromCharCode(65 + optIdx) }}. {{ option }}
                          </span>
                        </div>
                        <p>
                          本人作答：<strong>{{ question.user_answer || '未作答' }}</strong> · 正确答案：<strong>{{ question.answer || '未记录' }}</strong> ·
                          {{ question.user_answer ? (question.correct ? '正确' : '错误') : '未作答' }}
                        </p>
                        <p v-if="question.explanation">解析：{{ question.explanation }}</p>
                      </article>
                      <p v-if="!attemptDetailsMap[attempt.id]?.data?.details?.length" class="edu-muted">该考试没有保存题目详情。</p>
                    </template>
                  </section>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div v-if="isManager" class="edu-detail-action-grid">
          <button type="button" class="edu-btn sm" :disabled="busyAction" @click="exportArchive('person-pdf')">
            <Download :size="14" /> 三级安全教育档案 PDF
          </button>
          <button type="button" class="edu-btn sm" :disabled="busyAction" @click="exportArchive('person-zip')">
            <Download :size="14" /> 完整档案包
          </button>
        </div>
      </template>

      <!-- Tab 3: Medical Report -->
      <template v-else-if="activeTab === 'medical'">
        <div v-if="detail.medical_asset_id && medicalReportInfo" class="edu-medical-card">
          <div class="edu-medical-card-head">
            <div style="min-width: 0; flex: 1;">
              <strong style="display: block; font-size: 13.5px; color: var(--edu-ink); overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">
                {{ medicalReportInfo.name || `${detail.name}-体检报告` }}
              </strong>
              <span class="edu-muted" style="font-size: 11.5px;">
                {{ medicalFormatLabel }}
                <template v-if="medicalReportInfo.size"> · {{ formatBytes(medicalReportInfo.size) }}</template>
              </span>
            </div>
            <div style="display: flex; gap: 6px; flex-wrap: wrap; align-items: center;">
              <button v-if="isMedicalImage" type="button" class="edu-btn sm" @click="previewCurrentMedical">
                <Eye :size="13" /> 查看大图
              </button>
              <button v-else-if="isMedicalPdf" type="button" class="edu-btn sm" @click="previewCurrentMedical">
                <ExternalLink :size="13" /> 新窗口查看
              </button>
              <button
                type="button"
                class="edu-btn sm"
                @click="triggerEduDownload(eduAssetUrl(detail.medical_asset_id!, { download: true }), medicalReportInfo.name || `${detail.name}-体检报告`)"
              >
                <Download :size="13" /> 下载
              </button>
              <button
                v-if="isManager"
                type="button"
                class="edu-btn primary sm"
                :disabled="medicalUploading"
                @click="medicalCamOpen = true"
              >
                <Camera :size="13" /> 更换 / 重拍
              </button>
            </div>
          </div>

          <button
            v-if="isMedicalImage"
            type="button"
            class="edu-medical-image-btn"
            aria-label="查看体检报告大图"
            @click="previewCurrentMedical"
          >
            <img :src="eduAssetUrl(detail.medical_asset_id, { thumbnail: 960 })" alt="体检报告" />
          </button>

          <iframe
            v-else-if="isMedicalPdf"
            :src="eduAssetUrl(detail.medical_asset_id)"
            class="edu-medical-pdf-frame"
            title="体检报告 PDF 预览"
          />

          <div v-else class="edu-medical-doc-box">
            <span class="edu-document-icon"><BookOpenText :size="24" /></span>
            <div style="min-width: 0; flex: 1;">
              <strong style="display: block; font-size: 13.5px; color: var(--edu-ink);">{{ medicalReportInfo.name }}</strong>
              <p class="edu-muted" style="margin: 4px 0 0; font-size: 12px;">
                已上传{{ medicalFormatLabel }}，点击右侧按钮下载查看完整内容。
              </p>
            </div>
            <button
              type="button"
              class="edu-btn primary sm"
              @click="triggerEduDownload(eduAssetUrl(detail.medical_asset_id!, { download: true }), medicalReportInfo.name || `${detail.name}-体检报告`)"
            >
              <Download :size="14" /> 下载查看
            </button>
          </div>
        </div>

        <div v-else class="edu-empty">
          <span class="edu-empty-icon"><ShieldCheck :size="24" /></span>
          <h3>暂未上传体检报告</h3>
          <p>支持现场拍照、相册选图或上传 PDF / Word / Excel 体检报告文档。</p>
          <button v-if="isManager" type="button" class="edu-btn primary sm" @click="medicalCamOpen = true">
            <Camera :size="14" /> 拍照 / 上传体检报告
          </button>
        </div>
      </template>

      <!-- Tab 4: Certificates (Native CSS Scroll-Snap Swipe Reveal) -->
      <template v-else-if="activeTab === 'certs'">
        <div v-if="detail.certificates.length">
          <div v-for="c in detail.certificates" :key="c.id" class="edu-swipe-reveal">
            <div class="edu-swipe-reveal-content">
              <div style="display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;">
                <div style="min-width: 0; flex: 1;">
                  <strong style="display: block; font-size: 13.5px;">{{ c.name }}</strong>
                  <span class="edu-muted" style="font-size: 11.5px;">
                    证号：{{ c.number || '—' }} · 有效期：{{ c.expires_on || '长期' }}
                  </span>
                </div>
                <div style="display: flex; gap: 6px; align-items: center;">
                  <button
                    v-if="c.asset_id"
                    type="button"
                    class="edu-btn sm"
                    @click="openLightbox(eduAssetUrl(c.asset_id), c.name)"
                  >
                    <Eye :size="13" /> 查看
                  </button>
                  <button
                    v-if="c.asset_id"
                    type="button"
                    class="edu-icon-btn"
                    title="下载附件"
                    @click="triggerEduDownload(eduAssetUrl(c.asset_id, { download: true }), c.name)"
                  >
                    <Download :size="14" />
                  </button>
                </div>
              </div>
            </div>

            <div v-if="isManager" class="edu-swipe-reveal-panel">
              <button
                type="button"
                class="edu-swipe-reveal-action"
                @click="askConfirm('删除资质证书', `确定删除资质证书「${c.name}」吗？`, true, () => deleteCert(c.id))"
              >
                <Trash2 :size="14" /> 删除
              </button>
            </div>
          </div>
        </div>

        <div v-else class="edu-empty">
          <span class="edu-empty-icon"><ShieldCheck :size="24" /></span>
          <h3>尚未添加资质证书</h3>
          <p>特种作业等证件可在“编辑档案”中拍照识别并上传保存。</p>
        </div>
      </template>

      <!-- Tab 4: Entry & Transfer History -->
      <template v-else>
        <div v-if="entryHistoryItems.length" class="edu-entry-history-list">
          <div
            v-for="item in entryHistoryItems"
            :key="item.id"
            :class="['edu-entry-history-item', { 'is-transfer': item.isTransfer }]"
          >
            <span class="edu-entry-history-dot" aria-hidden="true" />
            <span>{{ item.text }}</span>
          </div>
        </div>

        <div v-else class="edu-empty" style="padding: 28px;">
          <p>暂无进场记录</p>
        </div>
      </template>
    </div>

    <EduImageLightbox v-model:open="lightboxOpen" :src="lightboxSrc" :title="lightboxTitle" />

    <QuickCameraModal
      v-model:open="medicalCamOpen"
      mode="medical"
      title="体检报告"
      :current-asset-id="detail?.medical_asset_id"
      :uploading="medicalUploading"
      @capture="onMedicalUpload"
      @preview="previewCurrentMedical"
    />

    <!-- Confirm Dialog -->
    <EduModal v-model:open="confirmOpen" :title="confirmTitle" center-spring swipe-to-close :close-disabled="busyAction">
      <div class="edu-confirm-icon">
        <Users :size="26" />
      </div>
      <p class="edu-confirm-desc">{{ confirmDesc }}</p>
      <div class="edu-form-footer" style="border-top: 0; padding-top: 0;">
        <button type="button" class="edu-btn" @click="confirmOpen = false">取消</button>
        <button type="button" :class="['edu-btn', confirmDanger ? 'danger' : 'primary']" :disabled="busyAction" @click="runConfirm">
          {{ busyAction ? '处理中…' : `确认${confirmTitle}` }}
        </button>
      </div>
    </EduModal>

    <!-- Reentry Dialog -->
    <EduModal v-model:open="reentryOpen" title="办理再次进场" center-spring swipe-to-close :close-disabled="busyAction">
      <div v-if="areas.length > 0" class="edu-field">
        <div class="edu-field-control label-raised">
          <select :value="reentryAreaId ?? ''" @change="reentryAreaId = ($event.target as HTMLSelectElement).value ? Number(($event.target as HTMLSelectElement).value) : undefined">
            <option value="">{{ defaultAreaId ? '默认归属主区域' : '暂未分配区域' }}</option>
            <option v-for="a in areas" :key="a.id" :value="a.id">{{ a.full_name }}</option>
          </select>
          <label>所属区域</label>
        </div>
      </div>
      <div class="edu-field">
        <div class="edu-field-control label-raised">
          <select :value="reentryCompanyId ?? ''" @change="reentryCompanyId = ($event.target as HTMLSelectElement).value ? Number(($event.target as HTMLSelectElement).value) : undefined">
            <option value="">选择所属单位</option>
            <option v-for="c in companies" :key="c.value" :value="c.value">{{ c.label }}</option>
          </select>
          <label>所属参建单位</label>
        </div>
      </div>
      <div class="edu-field">
        <div class="edu-field-control label-raised">
          <select :value="reentryTeamId ?? ''" @change="reentryTeamId = ($event.target as HTMLSelectElement).value ? Number(($event.target as HTMLSelectElement).value) : undefined">
            <option value="">选择所属班组</option>
            <option v-for="t in teams" :key="t.value" :value="t.value">{{ t.label }}</option>
          </select>
          <label>所属班组</label>
        </div>
      </div>
      <div class="edu-field">
        <div class="edu-field-control label-raised">
          <select v-model="reentryJob">
            <option v-for="j in JOB_TYPES" :key="j" :value="j">{{ j }}</option>
          </select>
          <label>工种 / 岗位</label>
        </div>
      </div>
      <div class="edu-form-footer">
        <button type="button" class="edu-btn" @click="reentryOpen = false">取消</button>
        <button type="button" class="edu-btn primary" :disabled="busyAction" @click="submitReentry">
          {{ busyAction ? '提交中…' : '确认进场' }}
        </button>
      </div>
    </EduModal>
  </EduModal>
</template>
