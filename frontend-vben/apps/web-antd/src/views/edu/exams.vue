<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue';
import { message } from 'ant-design-vue';
import {
  ArrowUpToLine,
  Check,
  ChevronRight,
  CircleCheckBig,
  ClipboardCheck,
  Download,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  X,
} from '@vben/icons';
import { useUserStore } from '@vben/stores';
import { canEditEdu } from '#/api/fieldwork';
import {
  EDU_LEVELS,
  eduAreaFilter,
  eduGet,
  eduPost,
  fetchEduAreas,
  formatEduAreaScopeLabel,
  formatEduDate,
  syncEduAreaFilterWithContext,
  triggerEduDownload,
  type EduAreaContext,
  type EduAttempt,
  type EduExamResult,
  type EduLegacyDetail,
  type EduQuestion,
} from '#/api/edu';
import EduModal from './components/EduModal.vue';
import EduSlidingTabs from './components/EduSlidingTabs.vue';
import './edu-system.css';

const userStore = useUserStore();
const activeTab = ref<'results' | 'bank'>('results');
const levelFilter = ref<number>(0);
const search = ref('');
const loading = ref(false);
const errorText = ref('');

const results = ref<EduExamResult[]>([]);
const questions = ref<EduQuestion[]>([]);
const areaContext = ref<EduAreaContext | null>(null);

// Result detail modal
const detailOpen = ref(false);
const detailLoading = ref(false);
const currentResult = ref<EduExamResult | null>(null);
const attemptDetail = ref<EduAttempt | null>(null);
const legacyDetail = ref<EduLegacyDetail | null>(null);

// Add question modal
const addQuestionOpen = ref(false);
const questionSaving = ref(false);
const questionForm = reactive({
  level: 1,
  kind: 'single' as 'single' | 'multiple' | 'judge' | 'blank',
  prompt: '',
  options: ['', '', '', ''],
  answer: 'A',
  explanation: '',
});

// Excel question import modal
const importOpen = ref(false);
const importLevel = ref(1);
const importBusy = ref(false);
const importFile = ref<File | null>(null);

const canEdit = computed(() => canEditEdu(userStore.userRoles));
const isUnboundNonAdmin = computed(() =>
  Boolean(areaContext.value && !areaContext.value.is_unrestricted && !areaContext.value.managed_area_id),
);
const areaScopeLabel = computed(() => formatEduAreaScopeLabel(areaContext.value, eduAreaFilter.value));

const filteredResults = computed(() =>
  results.value.filter((r) => {
    if (levelFilter.value && r.level !== levelFilter.value) return false;
    if (search.value.trim() && !r.name.includes(search.value.trim())) return false;
    return true;
  }),
);

const filteredQuestions = computed(() =>
  questions.value.filter((q) => {
    if (levelFilter.value && q.level !== levelFilter.value) return false;
    if (search.value.trim() && !q.prompt.includes(search.value.trim())) return false;
    return true;
  }),
);

const liveCount = computed(() => results.value.filter((r) => !r.legacy && r.status === 'submitted').length);
const passedCount = computed(() => results.value.filter((r) => !r.legacy && r.passed).length);
const legacyCount = computed(() => results.value.filter((r) => r.legacy).length);

const mainTabs = computed(() => [
  { key: 'results', label: '考核成绩记录', count: filteredResults.value.length },
  { key: 'bank', label: canEdit.value ? '安全题库维护' : '安全题库', count: filteredQuestions.value.length },
]);

const levelTabs = [
  { key: '0', label: '全部级别' },
  { key: '1', label: '公司级' },
  { key: '2', label: '项目级' },
  { key: '3', label: '班组级' },
];

function kindLabel(k: string): string {
  if (k === 'single') return '单选';
  if (k === 'multiple') return '多选';
  if (k === 'judge') return '判断';
  if (k === 'blank') return '填空';
  return k;
}

async function loadAll() {
  loading.value = true;
  errorText.value = '';
  try {
    const areas = await fetchEduAreas();
    areaContext.value = areas;
    const activeArea = syncEduAreaFilterWithContext(areas);
    const qs = activeArea !== 0 ? `?area_id=${activeArea}` : '';
    const [resRows, qRows] = await Promise.all([
      eduGet<EduExamResult[]>(`/exam-results${qs}`),
      eduGet<EduQuestion[]>('/questions'),
    ]);
    results.value = resRows;
    questions.value = qRows;
  } catch (err: any) {
    errorText.value = err?.message || '加载考试数据失败';
  } finally {
    loading.value = false;
  }
}

onMounted(loadAll);

async function openResultDetail(row: EduExamResult) {
  currentResult.value = row;
  attemptDetail.value = null;
  legacyDetail.value = null;
  detailOpen.value = true;
  detailLoading.value = true;
  try {
    if (row.legacy) {
      const numericId = String(row.id).replace(/^legacy-/, '');
      legacyDetail.value = await eduGet<EduLegacyDetail>(`/legacy-exams/${numericId}`);
    } else {
      attemptDetail.value = await eduGet<EduAttempt>(`/exam/${row.id}`);
    }
  } catch (err: any) {
    message.error(err?.message || '读取答卷详情失败');
  } finally {
    detailLoading.value = false;
  }
}

async function exportAttemptPdf(attemptId: string) {
  try {
    const out = await eduPost<{ url: string; name: string }>('/exports', {
      kind: 'exam',
      attempt_id: attemptId,
    });
    triggerEduDownload(out.url, out.name);
    message.success('考核试卷 PDF 已生成');
  } catch (err: any) {
    message.error(err?.message || '导出试卷失败');
  }
}

async function toggleQuestion(q: EduQuestion) {
  try {
    const res = await eduPost<{ active: boolean }>(`/questions/${q.id}/toggle`);
    q.active = res.active;
    message.success(res.active ? '题目已启用' : '题目已停用');
  } catch (err: any) {
    message.error(err?.message || '切换状态失败');
  }
}

function openAddQuestion() {
  questionForm.level = levelFilter.value || 1;
  questionForm.kind = 'single';
  questionForm.prompt = '';
  questionForm.options = ['', '', '', ''];
  questionForm.answer = 'A';
  questionForm.explanation = '';
  addQuestionOpen.value = true;
}

async function saveQuestion() {
  if (questionForm.prompt.trim().length < 2) {
    message.warning('请输入题干');
    return;
  }
  const cleanOptions =
    questionForm.kind === 'single' || questionForm.kind === 'multiple'
      ? questionForm.options.map((o) => o.trim()).filter(Boolean)
      : [];
  questionSaving.value = true;
  try {
    await eduPost('/questions', {
      level: questionForm.level,
      kind: questionForm.kind,
      prompt: questionForm.prompt.trim(),
      options: cleanOptions,
      answer: questionForm.answer.trim(),
      explanation: questionForm.explanation.trim(),
    });
    addQuestionOpen.value = false;
    message.success('题目已保存到题库');
    await loadAll();
  } catch (err: any) {
    message.error(err?.message || '保存题目失败');
  } finally {
    questionSaving.value = false;
  }
}

async function submitBankImport() {
  if (!importFile.value) return;
  importBusy.value = true;
  try {
    const fd = new FormData();
    fd.append('level', String(importLevel.value));
    fd.append('file', importFile.value);
    const out = await eduPost<{ created: number; updated: number }>('/questions/import', fd);
    message.success(`导入成功：新增 ${out.created} 题，更新 ${out.updated} 题`);
    importFile.value = null;
    importOpen.value = false;
    await loadAll();
  } catch (err: any) {
    message.error(err?.message || '导入题库失败');
  } finally {
    importBusy.value = false;
  }
}
</script>

<template>
  <div class="edu-scope">
    <div class="edu-page-shell">
      <header class="edu-page-head">
        <div>
          <span class="edu-eyebrow">EXAMS &amp; QUESTION BANK</span>
          <h1>考试成绩与题库管理</h1>
          <p>在线考核成绩查询、历史系统迁移考卷追溯、三级题库维护与 Excel 导入</p>
          <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-top: 6px;">
            <span v-if="areaScopeLabel" class="edu-badge blue">区域：{{ areaScopeLabel }}</span>
            <span v-if="!canEdit" class="edu-badge amber">只读查看模式</span>
          </div>
        </div>
        <div class="edu-page-actions">
          <button v-if="canEdit" type="button" class="edu-btn" @click="importOpen = true">
            <ArrowUpToLine :size="14" /> Excel 导入题库
          </button>
          <button v-if="canEdit" type="button" class="edu-btn primary" @click="openAddQuestion">
            <Plus :size="14" /> 新增题目
          </button>
          <button type="button" class="edu-btn" :disabled="loading" @click="loadAll">
            <RefreshCw :size="14" :class="{ 'edu-spin': loading }" /> 刷新
          </button>
        </div>
      </header>

      <aside
        v-if="isUnboundNonAdmin"
        class="edu-archive-note"
        style="margin-bottom: 14px; border-color: rgba(245, 158, 11, 0.38); background: rgba(245, 158, 11, 0.08);"
      >
        <ShieldCheck :size="18" style="color: #d97706; flex-shrink: 0; margin-top: 2px;" />
        <div>
          <strong style="display: block; color: var(--edu-ink); font-size: 13px;">尚未绑定所属区域</strong>
          <p style="margin: 3px 0 0;">当前账号暂未绑定负责区域，无法查看其他区域的考试成绩记录；可查阅公共三级安全题库。</p>
        </div>
      </aside>

      <!-- 3-metric Stat Strip -->
      <section class="edu-exam-stat-strip">
        <div>
          <span class="edu-roster-summary-icon"><ClipboardCheck :size="20" /></span>
          <div>
            <strong>{{ liveCount }}</strong>
            <span>本系统已交卷考次</span>
          </div>
        </div>
        <div>
          <span class="edu-roster-summary-icon" style="background: var(--edu-success-bg); color: var(--edu-success);"><CircleCheckBig :size="20" /></span>
          <div>
            <strong style="color: var(--edu-success);">{{ passedCount }}</strong>
            <span>本系统考核合格人次</span>
          </div>
        </div>
        <div>
          <span class="edu-roster-summary-icon" style="background: var(--edu-warning-bg); color: var(--edu-warning);"><ShieldCheck :size="20" /></span>
          <div>
            <strong style="color: var(--edu-warning);">{{ legacyCount }}</strong>
            <span>历史系统迁移留档成绩</span>
          </div>
        </div>
      </section>

      <div v-if="errorText" class="edu-banner error">{{ errorText }}</div>

      <section class="edu-panel">
        <div class="edu-filter-bar">
          <EduSlidingTabs
            :value="activeTab"
            :items="mainTabs"
            aria-label="成绩与题库切换"
            @change="(k) => (activeTab = k as 'results' | 'bank')"
          />
          <EduSlidingTabs
            :value="String(levelFilter)"
            :items="levelTabs"
            aria-label="级别筛选"
            @change="(k) => (levelFilter = Number(k))"
          />
        </div>

        <div class="edu-table-tools">
          <label class="edu-search-field" style="max-width: 480px;">
            <Search :size="15" />
            <input v-model="search" type="search" :placeholder="activeTab === 'results' ? '按参考人员姓名过滤…' : '按题干关键词搜索题库…'" />
            <button v-if="search" type="button" class="edu-icon-btn" style="width: 24px; height: 24px; min-width: 24px; border: 0;" @click="search = ''">
              <X :size="13" />
            </button>
          </label>
        </div>

        <!-- Tab 1: Exam Results List -->
        <div v-if="activeTab === 'results'">
          <div v-if="loading && !results.length" class="edu-loading">正在加载考核成绩…</div>
          <div v-else-if="!filteredResults.length" class="edu-empty">
            <span class="edu-empty-icon"><ClipboardCheck :size="24" /></span>
            <h3>暂无考核成绩记录</h3>
            <p>工人完成视频或现场培训后参加考核，交卷记录将自动归档至此。</p>
          </div>
          <div v-else>
            <button
              v-for="row in filteredResults"
              :key="row.id"
              type="button"
              class="edu-result-row"
              @click="openResultDetail(row)"
            >
              <span :class="['edu-result-symbol', { passed: row.passed }]">
                <CircleCheckBig v-if="row.passed" :size="18" />
                <ClipboardCheck v-else :size="18" />
              </span>
              <div style="flex: 1; min-width: 0;">
                <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
                  <strong style="font-size: 14px;">{{ row.name }}</strong>
                  <span class="edu-badge blue">{{ row.level ? EDU_LEVELS[row.level - 1] : '综合考卷' }}</span>
                  <span v-if="row.area_name" class="edu-badge green">{{ row.area_name }}</span>
                  <span v-if="row.legacy" class="edu-badge amber">历史迁移</span>
                  <span v-else :class="['edu-badge', row.passed ? 'green' : row.status === 'submitted' ? 'red' : 'amber']">
                    {{ row.status === 'submitted' ? (row.passed ? '合格' : '未合格') : '作答中' }}
                  </span>
                </div>
                <p class="edu-muted" style="margin: 4px 0 0; font-size: 11.5px;">
                  交卷时间：{{ row.legacy ? row.submitted_at : formatEduDate(row.submitted_at, true) }}
                </p>
              </div>
              <div style="font-size: 22px; font-weight: 800;" :style="{ color: row.passed ? 'var(--edu-success)' : row.legacy ? 'var(--edu-warning)' : 'var(--edu-danger)' }">
                {{ row.score ?? '--' }}<small style="font-size: 11px; font-weight: 500; margin-left: 2px;">分</small>
              </div>
              <ChevronRight :size="16" style="color: var(--edu-ink-soft);" />
            </button>
          </div>
        </div>

        <!-- Tab 2: Question Bank Cards -->
        <div v-else>
          <div v-if="loading && !questions.length" class="edu-loading">正在加载题库…</div>
          <div v-else-if="!filteredQuestions.length" class="edu-empty">
            <span class="edu-empty-icon"><ClipboardCheck :size="24" /></span>
            <h3>暂无题库题目</h3>
            <p>{{ canEdit ? '可点击上方“新增题目”逐条录入或批量导入 Excel 题库。' : '当前暂未录入匹配的题库题目。' }}</p>
          </div>
          <div v-else>
            <article v-for="(q, idx) in filteredQuestions" :key="q.id" :class="['edu-question-card', { disabled: !q.active }]">
              <header style="display: flex; align-items: center; gap: 10px; flex-wrap: wrap;">
                <span style="font-weight: 700; color: var(--edu-primary); font-size: 13px;">#{{ String(idx + 1).padStart(2, '0') }}</span>
                <span class="edu-badge blue">{{ EDU_LEVELS[q.level - 1] }}</span>
                <span class="edu-badge">{{ kindLabel(q.kind) }}</span>
                <button
                  v-if="canEdit"
                  type="button"
                  :class="['edu-btn sm', q.active ? 'soft' : '']"
                  style="margin-left: auto;"
                  @click="toggleQuestion(q)"
                >
                  {{ q.active ? '已启用 · 点击停用' : '已停用 · 点击启用' }}
                </button>
                <span v-else :class="['edu-badge', q.active ? 'green' : '']" style="margin-left: auto;">
                  {{ q.active ? '已启用' : '已停用' }}
                </span>
              </header>
              <h3 style="margin: 10px 0 8px; font-size: 14px; font-weight: 600; line-height: 1.6;">{{ q.prompt }}</h3>
              <div v-if="q.options?.length" class="edu-question-options">
                <span v-for="(opt, oIdx) in q.options" :key="oIdx">
                  {{ String.fromCharCode(65 + Number(oIdx)) }}. {{ opt }}
                </span>
              </div>
              <div class="edu-question-analysis">
                <strong style="color: var(--edu-success); margin-right: 8px;">标准答案：{{ q.answer }}</strong>
                <span v-if="q.explanation">{{ q.explanation }}</span>
              </div>
            </article>
          </div>
        </div>
      </section>

      <!-- Result Detail Modal -->
      <EduModal
        v-model:open="detailOpen"
        :title="currentResult?.legacy ? '历史迁移考卷详情' : '本系统考核答卷明细'"
        eyebrow="EXAM RECORD"
        wide
        frosted-sheet
        swipe-to-close
      >
        <div v-if="detailLoading" class="edu-loading">正在读取答卷详情…</div>
        <template v-else-if="currentResult">
          <div style="display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 14px 16px; border-radius: 12px; border: 1px solid var(--edu-line); background: var(--edu-surface-alt); margin-bottom: 16px; flex-wrap: wrap;">
            <div>
              <strong style="font-size: 16px;">{{ currentResult.name }} · {{ currentResult.level ? EDU_LEVELS[currentResult.level - 1] : '综合' }}</strong>
              <p class="edu-muted" style="margin: 4px 0 0;">
                {{ currentResult.legacy ? '历史旧系统迁移成绩（单独留档）' : `及格分数线 ${attemptDetail?.passing_score || 90} 分` }}
              </p>
            </div>
            <div style="display: flex; align-items: center; gap: 10px;">
              <span :class="['edu-badge', currentResult.passed ? 'green' : 'amber']" style="font-size: 14px; padding: 5px 12px;">
                {{ currentResult.score ?? '未交卷' }} 分
              </span>
              <button
                v-if="!currentResult.legacy && currentResult.status === 'submitted' && canEdit"
                type="button"
                class="edu-btn primary sm"
                @click="exportAttemptPdf(currentResult.id)"
              >
                <Download :size="13" /> 导出试卷 PDF
              </button>
            </div>
          </div>

          <div v-if="attemptDetail?.details?.length" style="display: flex; flex-direction: column; gap: 10px;">
            <div
              v-for="(item, idx) in attemptDetail.details"
              :key="item.id ?? idx"
              style="padding: 12px 14px; border-radius: 10px; border: 1px solid var(--edu-line);"
              :style="{ background: item.correct ? 'var(--edu-success-bg)' : 'var(--edu-danger-bg)' }"
            >
              <strong style="display: block; font-size: 13px;">{{ Number(idx) + 1 }}. {{ item.prompt }}</strong>
              <div v-if="item.options?.length" style="display: flex; flex-wrap: wrap; gap: 6px 14px; margin-top: 6px; font-size: 12px; color: var(--edu-ink-soft);">
                <span v-for="(opt, oIdx) in item.options" :key="oIdx">
                  {{ String.fromCharCode(65 + Number(oIdx)) }}. {{ opt }}
                </span>
              </div>
              <div style="display: flex; gap: 16px; margin-top: 6px; font-size: 12px; flex-wrap: wrap;">
                <span>作答：<strong>{{ item.user_answer || '未作答' }}</strong></span>
                <span>标准答案：<strong>{{ item.answer }}</strong></span>
                <span :class="['edu-badge', item.correct ? 'green' : 'red']">{{ item.correct ? '正确' : '错误' }}</span>
              </div>
              <div v-if="item.explanation" class="edu-muted" style="margin-top: 6px; font-size: 11.5px;">
                解析：{{ item.explanation }}
              </div>
            </div>
          </div>

          <div v-else-if="legacyDetail?.details?.length" style="display: flex; flex-direction: column; gap: 10px;">
            <div
              v-for="(item, idx) in legacyDetail.details"
              :key="item.id"
              style="padding: 12px 14px; border-radius: 10px; border: 1px solid var(--edu-line);"
              :style="{ background: item.is_correct ? 'var(--edu-success-bg)' : 'var(--edu-danger-bg)' }"
            >
              <strong style="display: block; font-size: 13px;">{{ Number(idx) + 1 }}. {{ item.question }}</strong>
              <div style="display: flex; gap: 16px; margin-top: 6px; font-size: 12px; flex-wrap: wrap;">
                <span>作答：<strong>{{ item.user_answer || '无' }}</strong></span>
                <span>标准答案：<strong>{{ item.correct_answer }}</strong></span>
              </div>
            </div>
          </div>

          <div v-else class="edu-empty" style="padding: 28px;"><p>暂无逐题作答明细</p></div>
        </template>
      </EduModal>

      <!-- Add Question Modal -->
      <EduModal v-model:open="addQuestionOpen" title="新增安全考核题目" center-spring swipe-to-close :close-disabled="questionSaving">
        <form @submit.prevent="saveQuestion">
          <div class="edu-form-grid">
            <div class="edu-field">
              <div class="edu-field-control label-raised">
                <select v-model.number="questionForm.level">
                  <option v-for="(lv, idx) in EDU_LEVELS" :key="lv" :value="idx + 1">{{ lv }}</option>
                </select>
                <label>所属级别</label>
              </div>
            </div>
            <div class="edu-field">
              <div class="edu-field-control label-raised">
                <select v-model="questionForm.kind">
                  <option value="single">单选题</option>
                  <option value="multiple">多选题</option>
                  <option value="judge">判断题</option>
                  <option value="blank">填空题</option>
                </select>
                <label>题目类型</label>
              </div>
            </div>
          </div>
          <div class="edu-field">
            <div class="edu-field-control edu-textarea-control">
              <textarea v-model="questionForm.prompt" rows="3" placeholder="输入清晰完整的考题题干" required />
              <label>题干内容 *</label>
            </div>
          </div>
          <div v-if="questionForm.kind === 'single' || questionForm.kind === 'multiple'" class="edu-form-grid">
            <div v-for="i in 4" :key="i" class="edu-field">
              <div class="edu-field-control">
                <input v-model="questionForm.options[i - 1]" :placeholder="`选项 ${String.fromCharCode(64 + i)} 内容`" />
                <label>选项 {{ String.fromCharCode(64 + i) }}</label>
              </div>
            </div>
          </div>
          <div class="edu-field">
            <div class="edu-field-control">
              <input v-model="questionForm.answer" placeholder="单选填 A，多选填 AB，判断填 正确/错误" required />
              <label>标准答案 *</label>
            </div>
          </div>
          <div class="edu-field">
            <div class="edu-field-control">
              <input v-model="questionForm.explanation" placeholder="选填答案解析说明" />
              <label>题目解析</label>
            </div>
          </div>
          <div class="edu-form-footer">
            <button type="button" class="edu-btn" @click="addQuestionOpen = false">取消</button>
            <button type="submit" class="edu-btn primary" :disabled="questionSaving">
              <Check :size="14" /> {{ questionSaving ? '保存中…' : '保存题目' }}
            </button>
          </div>
        </form>
      </EduModal>

      <!-- Import Question Bank Modal -->
      <EduModal v-model:open="importOpen" title="Excel 导入安全考核题库" center-spring swipe-to-close :close-disabled="importBusy">
        <div class="edu-field">
          <div class="edu-field-control label-raised">
            <select v-model.number="importLevel">
              <option v-for="(lv, idx) in EDU_LEVELS" :key="lv" :value="idx + 1">{{ lv }}</option>
            </select>
            <label>导入目标级别</label>
          </div>
        </div>
        <label class="edu-upload-zone" style="margin: 8px 0 12px;">
          <ArrowUpToLine :size="24" style="color: var(--edu-primary); margin-bottom: 6px;" />
          <strong>{{ importFile ? importFile.name : '点击选择题库 .xlsx 文件' }}</strong>
          <span class="edu-muted">支持单选、多选、判断与填空标准模板</span>
          <input type="file" accept=".xlsx" @change="(e) => (importFile = ((e.target as HTMLInputElement).files?.[0] || null))" />
        </label>
        <div class="edu-form-footer">
          <button type="button" class="edu-btn" @click="importOpen = false">取消</button>
          <button type="button" class="edu-btn primary" :disabled="!importFile || importBusy" @click="submitBankImport">
            {{ importBusy ? '导入中…' : '确认导入题库' }}
          </button>
        </div>
      </EduModal>
    </div>
  </div>
</template>
