<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { message } from 'ant-design-vue';
import {
  Check,
  ChevronLeft,
  ChevronRight,
  CircleCheckBig,
  ClipboardCheck,
  ClipboardList,
  LoaderCircle,
  LockKeyhole,
  RotateCw,
} from '@vben/icons';
import {
  EDU_LEVELS,
  setWorkerCsrf,
  workerGet,
  workerPost,
  workerPut,
  type EduAttempt,
  type EduPerson,
  type EduUser,
} from '#/api/edu';
import EduModal from './components/EduModal.vue';
import SignaturePad from './components/SignaturePad.vue';
import './edu-system.css';

const route = useRoute();
const router = useRouter();
const attemptId = computed(() => String(route.params.attemptId || ''));

const loading = ref(true);
const errorText = ref('');
const user = ref<EduUser | null>(null);
const person = ref<EduPerson | null>(null);
const attempt = ref<EduAttempt | null>(null);

const answers = ref<Record<string, string>>({});
const currentIndex = ref(0);
const remaining = ref(0);
const saveStatus = ref('已同步');
const submitting = ref(false);
const confirmOpen = ref(false);
const submitError = ref('');
const sheetOpen = ref(false);

let revision = 0;
let hydratedId = '';
let saveQueue: Promise<void> = Promise.resolve();
let countdownTimer: number | null = null;
let driftMs = 0;

function draftKey(att: EduAttempt): string {
  return `exam-${att.id}-${att.paper_version || 'legacy'}`;
}

const currentQuestion = computed(() => attempt.value?.questions[currentIndex.value] || null);
const totalQuestions = computed(() => attempt.value?.questions.length || 0);
const answeredCount = computed(() => Object.values(answers.value).filter((v) => Boolean(v && v.trim())).length);
const examPercent = computed(() =>
  totalQuestions.value ? Math.round((answeredCount.value / totalQuestions.value) * 100) : 0,
);

const timerText = computed(() => {
  const m = Math.floor(remaining.value / 60);
  const s = remaining.value % 60;
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
});

function kindTitle(kind: string): string {
  if (kind === 'judge') return '判断题';
  if (kind === 'single') return '单项选择题';
  if (kind === 'multiple') return '多项选择题';
  return '填空题';
}

async function loadExam() {
  loading.value = true;
  errorText.value = '';
  try {
    const me = await workerGet<EduUser>('/auth/me');
    if (me.csrf) setWorkerCsrf(me.csrf);
    user.value = me;

    const [att, p] = await Promise.all([
      workerGet<EduAttempt>(`/exam/${encodeURIComponent(attemptId.value)}`),
      me.role === 'worker' && me.person_id
        ? workerGet<EduPerson>(`/people/${me.person_id}`).catch(() => null)
        : Promise.resolve(null),
    ]);
    attempt.value = att;
    person.value = p;
    hydrateAttempt(att);
  } catch (err: any) {
    errorText.value = err?.message || '无法加载试卷，请重新扫码进入';
  } finally {
    loading.value = false;
  }
}

function hydrateAttempt(att: EduAttempt) {
  if (hydratedId === att.id) return;
  hydratedId = att.id;

  let restoredAnswers = { ...att.answers };
  let restoredIndex = att.current_index || 0;
  let savedRevision = att.save_revision || 0;

  try {
    const raw = localStorage.getItem(draftKey(att)) || sessionStorage.getItem(draftKey(att)) || 'null';
    const draft = JSON.parse(raw);
    if (att.status === 'active' && draft && (!draft.save_revision || draft.save_revision > savedRevision)) {
      const validIds = new Set(att.questions.map((q) => String(q.id)));
      const incoming = Object.entries(draft.answers || draft).filter(
        ([k, v]) => validIds.has(k) && typeof v === 'string',
      );
      restoredAnswers = { ...restoredAnswers, ...Object.fromEntries(incoming as [string, string][]) };
      if (Number.isInteger(draft.current_index)) restoredIndex = draft.current_index;
      savedRevision = Math.max(savedRevision, Number(draft.save_revision) || 0);
    }
  } catch {
    // fallback to server state
  }

  restoredIndex = Math.max(0, Math.min(restoredIndex, Math.max(0, att.questions.length - 1)));
  answers.value = restoredAnswers;
  currentIndex.value = restoredIndex;
  revision = savedRevision;

  if (att.status === 'active') {
    driftMs = Date.parse(att.server_now) - Date.now();
    startCountdown();
  }
}

function startCountdown() {
  if (countdownTimer !== null) window.clearInterval(countdownTimer);
  const tick = () => {
    if (!attempt.value || attempt.value.status !== 'active') return;
    const sec = Math.max(0, Math.floor((Date.parse(attempt.value.expires_at) - Date.now() - driftMs) / 1000));
    remaining.value = sec;
    if (sec === 0) {
      void submitExam();
    }
  };
  tick();
  countdownTimer = window.setInterval(tick, 1000);
}

function saveProgress(): Promise<void> {
  const att = attempt.value;
  if (!att || att.status !== 'active' || hydratedId !== att.id) return Promise.resolve();
  const rev = ++revision;
  const payload = {
    answers: answers.value,
    current_index: currentIndex.value,
    paper_version: att.paper_version,
    save_revision: rev,
  };
  const serialized = JSON.stringify(payload);
  try {
    localStorage.setItem(draftKey(att), serialized);
  } catch {
    // ignore storage quota error
  }
  saveStatus.value = '正在保存…';
  return workerPut<{ saved: boolean }>(`/exam/${att.id}/answers`, payload, { keepalive: true })
    .then((res) => {
      if (rev !== revision || hydratedId !== att.id) return;
      saveStatus.value = res.saved ? '已同步到服务器' : '进度已在其他页面更新';
      if (res.saved) {
        try {
          if (localStorage.getItem(draftKey(att)) === serialized) {
            localStorage.removeItem(draftKey(att));
          }
          sessionStorage.removeItem(draftKey(att));
        } catch {
          // ignore
        }
      }
    })
    .catch((err: any) => {
      if (rev !== revision || hydratedId !== att.id) return;
      const msg = String(err?.message || '');
      saveStatus.value = msg.includes('已更新') ? msg : '暂未同步，已本地暂存';
      if (msg.includes('时间已到')) void submitExam();
    });
}

function chooseAnswer(val: string) {
  const q = currentQuestion.value;
  if (!q) return;
  let nextVal = val;
  if (q.kind === 'multiple') {
    const set = new Set((answers.value[String(q.id)] || '').split('').filter(Boolean));
    if (set.has(val)) set.delete(val);
    else set.add(val);
    nextVal = [...set].sort().join('');
  }
  answers.value = { ...answers.value, [String(q.id)]: nextVal };
  saveQueue = saveProgress();
}

function goQuestion(idx: number) {
  currentIndex.value = idx;
  sheetOpen.value = false;
  saveQueue = saveProgress();
}

async function submitExam() {
  const att = attempt.value;
  if (submitting.value || !att || att.status !== 'active') return;
  submitting.value = true;
  submitError.value = '';
  try {
    await saveQueue.catch(() => {});
    const res = await workerPost<EduAttempt>(`/exam/${att.id}/submit`, {
      answers: answers.value,
      paper_version: att.paper_version,
    });
    attempt.value = res;
    if (countdownTimer !== null) window.clearInterval(countdownTimer);
    try {
      localStorage.removeItem(draftKey(att));
      sessionStorage.removeItem(draftKey(att));
    } catch {
      // ignore
    }
    confirmOpen.value = false;
    if (user.value?.person_id) {
      person.value = await workerGet<EduPerson>(`/people/${user.value.person_id}`).catch(() => person.value);
    }
  } catch (err: any) {
    submitError.value = err?.message || '提交失败，已保存的答案不会丢失，请重试';
  } finally {
    submitting.value = false;
  }
}

async function retryNewExam() {
  if (!attempt.value) return;
  submitting.value = true;
  try {
    const next = await workerPost<EduAttempt>('/exam/start', {
      enrollment_id: attempt.value.enrollment_id,
      level: attempt.value.level,
    });
    hydratedId = '';
    await router.replace(`/edu-worker/exam/${next.id}`);
    attempt.value = next;
    hydrateAttempt(next);
  } catch (err: any) {
    message.error(err?.message || '重新开始考试失败');
  } finally {
    submitting.value = false;
  }
}

function flushOnHide() {
  if (document.hidden) void saveProgress();
}
function flushAlways() {
  void saveProgress();
}

function isOptionSelected(optionValue: string): boolean {
  const q = currentQuestion.value;
  if (!q) return false;
  const current = answers.value[String(q.id)] || '';
  if (q.kind === 'multiple') return current.includes(optionValue);
  return current === optionValue;
}

onMounted(() => {
  void loadExam();
  document.addEventListener('visibilitychange', flushOnHide);
  window.addEventListener('pagehide', flushAlways);
  window.addEventListener('online', flushAlways);
});

onBeforeUnmount(() => {
  if (countdownTimer !== null) window.clearInterval(countdownTimer);
  document.removeEventListener('visibilitychange', flushOnHide);
  window.removeEventListener('pagehide', flushAlways);
  window.removeEventListener('online', flushAlways);
});
</script>

<template>
  <div class="edu-scope" style="min-height: 100dvh; background: var(--edu-bg); padding: 16px 14px 40px;">
    <div style="max-width: 1020px; margin: 0 auto;">
      <div v-if="loading" class="edu-panel edu-loading" style="min-height: 260px;">
        <LoaderCircle :size="22" class="edu-spin" />
        <span>正在读取安全考核试卷…</span>
      </div>

      <section v-else-if="errorText || !attempt" class="edu-panel edu-empty">
        <span class="edu-empty-icon"><LockKeyhole :size="26" /></span>
        <h3>无法读取试卷</h3>
        <p>{{ errorText || '试卷不存在或无权访问' }}</p>
        <button type="button" class="edu-btn primary" @click="router.replace('/edu-worker')">返回个人中心</button>
      </section>

      <!-- Submitted Result + Inline Signature View -->
      <template v-else-if="attempt.status === 'submitted'">
        <section class="edu-panel" style="padding: 32px 24px; text-align: center; margin-bottom: 18px;">
          <div
            style="width: 72px; height: 72px; margin: 0 auto 16px; border-radius: 50%; display: grid; place-items: center;"
            :style="{
              background: attempt.passed ? 'var(--edu-success-bg)' : 'var(--edu-warning-bg)',
              color: attempt.passed ? 'var(--edu-success)' : 'var(--edu-warning)',
            }"
          >
            <CircleCheckBig v-if="attempt.passed" :size="36" />
            <ClipboardCheck v-else :size="36" />
          </div>
          <h2 style="margin: 0; font-size: 20px; font-weight: 700;">
            {{ attempt.passed ? '考核合格，已完成答题' : '本次得分未达及格线' }}
          </h2>
          <p class="edu-muted" style="margin: 6px 0 0;">
            {{ EDU_LEVELS[attempt.level - 1] }} · 及格线 {{ attempt.passing_score }} 分 · 共 {{ attempt.questions.length }} 题
          </p>
          <div
            style="font-size: 64px; font-weight: 800; line-height: 1.15; margin: 14px 0;"
            :style="{ color: attempt.passed ? 'var(--edu-success)' : 'var(--edu-warning)' }"
          >
            {{ attempt.score }}<small style="font-size: 16px; font-weight: 500; margin-left: 6px;">分</small>
          </div>
          <div style="display: flex; justify-content: center; gap: 10px; flex-wrap: wrap; margin-bottom: 16px;">
            <button
              v-if="!attempt.passed && user?.role === 'worker'"
              type="button"
              class="edu-btn primary"
              :disabled="submitting"
              @click="retryNewExam"
            >
              <RotateCw :size="15" /> 重新考试
            </button>
            <button type="button" class="edu-btn" @click="router.replace('/edu-worker')">返回任务首页</button>
          </div>

          <div v-if="attempt.passed && person && !person.progress[attempt.level - 1]?.signed" style="text-align: left; max-width: 560px; margin: 18px auto 0; padding-top: 18px; border-top: 1px solid var(--edu-line);">
            <SignaturePad
              inline
              :person="person"
              :level="attempt.level"
              @saved="message.success('签字完成，正在返回任务主页'); router.replace('/edu-worker')"
            />
          </div>
        </section>

        <section class="edu-panel">
          <header class="edu-panel-head">
            <div>
              <h2>逐题答题回顾 ({{ (attempt.details || []).length }} 题)</h2>
              <p>标绿色为答对题目，标红色为错题与正确解析</p>
            </div>
          </header>
          <div class="edu-panel-body" style="display: flex; flex-direction: column; gap: 10px;">
            <div
              v-for="(q, idx) in attempt.details || []"
              :key="q.id"
              style="padding: 13px 15px; border-radius: 11px; border: 1px solid var(--edu-line); font-size: 12.5px;"
              :style="{ background: q.correct ? 'var(--edu-success-bg)' : 'var(--edu-danger-bg)' }"
            >
              <strong style="display: block; font-size: 13.5px; margin-bottom: 6px;">{{ idx + 1 }}. {{ q.prompt }}</strong>
              <div v-if="q.options?.length" style="display: flex; flex-direction: column; gap: 3px; color: var(--edu-ink-soft); margin-bottom: 6px;">
                <span v-for="(opt, oi) in q.options" :key="oi">{{ String.fromCharCode(65 + oi) }}. {{ opt }}</span>
              </div>
              <div style="display: flex; gap: 14px; flex-wrap: wrap;">
                <span>本人作答：<strong>{{ q.user_answer || '未作答' }}</strong></span>
                <span>标准答案：<strong style="color: var(--edu-primary);">{{ q.answer }}</strong></span>
                <span :class="['edu-badge', q.correct ? 'green' : 'red']">{{ q.correct ? '正确' : '错误' }}</span>
              </div>
              <div v-if="q.explanation" class="edu-muted" style="margin-top: 6px;">解析：{{ q.explanation }}</div>
            </div>
          </div>
        </section>
      </template>

      <!-- Active Exam Runner -->
      <template v-else>
        <!-- Sticky Exam Header -->
        <header class="edu-panel" style="padding: 14px 18px; margin-bottom: 16px; display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;">
          <div>
            <strong style="display: block; font-size: 15px;">{{ EDU_LEVELS[attempt.level - 1] }}安全考核</strong>
            <span class="edu-muted">{{ saveStatus }}</span>
          </div>
          <div style="display: flex; align-items: center; gap: 10px;">
            <span :class="['edu-exam-timer', { urgent: remaining < 300 }]">{{ timerText }}</span>
            <button type="button" class="edu-btn sm edu-exam-sheet-mobile-btn" @click="sheetOpen = true">
              <ClipboardList :size="14" /> 答题卡 ({{ answeredCount }}/{{ totalQuestions }})
            </button>
          </div>
        </header>

        <div class="edu-exam-layout">
          <section v-if="currentQuestion" class="edu-exam-question-panel">
            <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 10px;">
              <span class="edu-badge blue">{{ kindTitle(currentQuestion.kind) }}</span>
              <span class="edu-muted">第 <strong>{{ currentIndex + 1 }}</strong> / {{ totalQuestions }} 题</span>
            </div>
            <div class="edu-progress-bar" style="margin-bottom: 20px;">
              <span :style="{ width: `${examPercent}%` }" />
            </div>

            <h2 style="margin: 0 0 22px; font-size: 18px; line-height: 1.7; font-weight: 600;">
              {{ currentQuestion.prompt }}
            </h2>

            <div v-if="currentQuestion.kind === 'blank'" class="edu-field">
              <div class="edu-field-control edu-textarea-control">
                <textarea
                  :value="answers[String(currentQuestion.id)] || ''"
                  rows="3"
                  placeholder="请填写答案内容"
                  @input="chooseAnswer(($event.target as HTMLTextAreaElement).value)"
                />
                <label>填空题答案</label>
              </div>
            </div>

            <div v-else class="edu-exam-options">
              <label
                v-for="(opt, idx) in currentQuestion.kind === 'judge' ? ['对', '错'] : currentQuestion.options"
                :key="idx"
                :class="{ checked: isOptionSelected(currentQuestion.kind === 'judge' ? opt : String.fromCharCode(65 + idx)) }"
              >
                <input
                  :type="currentQuestion.kind === 'multiple' ? 'checkbox' : 'radio'"
                  :name="`q-${currentQuestion.id}`"
                  :checked="isOptionSelected(currentQuestion.kind === 'judge' ? opt : String.fromCharCode(65 + idx))"
                  @change="chooseAnswer(currentQuestion.kind === 'judge' ? opt : String.fromCharCode(65 + idx))"
                />
                <span class="edu-option-key">{{ currentQuestion.kind === 'judge' ? opt : String.fromCharCode(65 + idx) }}</span>
                <span style="flex: 1;">{{ opt }}</span>
                <Check
                  v-if="isOptionSelected(currentQuestion.kind === 'judge' ? opt : String.fromCharCode(65 + idx))"
                  :size="16"
                />
              </label>
            </div>

            <div v-if="submitError" class="edu-form-error" style="margin-top: 14px;">{{ submitError }}</div>

            <div style="display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-top: 26px;">
              <button type="button" class="edu-btn" style="flex: 1;" :disabled="currentIndex === 0" @click="goQuestion(currentIndex - 1)">
                <ChevronLeft :size="15" /> 上一题
              </button>
              <button
                v-if="currentIndex < totalQuestions - 1"
                type="button"
                class="edu-btn primary"
                style="flex: 1;"
                @click="goQuestion(currentIndex + 1)"
              >
                下一题 <ChevronRight :size="15" />
              </button>
              <button
                v-else
                type="button"
                class="edu-btn primary"
                style="flex: 1;"
                @click="confirmOpen = true"
              >
                <Check :size="15" /> 检查并交卷
              </button>
            </div>
          </section>

          <!-- Desktop Sticky Answer Sheet -->
          <aside class="edu-answer-sheet edu-exam-sheet-desktop">
            <h2 style="margin: 0; font-size: 15px; display: flex; align-items: center; gap: 8px;">
              <ClipboardList :size="16" /> 答题卡
            </h2>
            <p class="edu-muted" style="margin: 6px 0 0;">已作答 {{ answeredCount }} / {{ totalQuestions }} 题</p>
            <div class="edu-answer-grid">
              <button
                v-for="(q, idx) in attempt.questions"
                :key="q.id"
                type="button"
                :class="{ current: currentIndex === idx, answered: Boolean(answers[String(q.id)]?.trim()) }"
                @click="goQuestion(idx)"
              >
                {{ idx + 1 }}
              </button>
            </div>
            <button type="button" class="edu-btn primary block" :disabled="submitting" @click="confirmOpen = true">
              交卷并计算成绩
            </button>
          </aside>
        </div>

        <!-- Mobile Answer Sheet Modal -->
        <EduModal v-model:open="sheetOpen" title="答题卡进度" swipe-to-close>
          <p class="edu-muted" style="margin: 0 0 12px;">已作答 {{ answeredCount }} / {{ totalQuestions }} 题 · 点击题号跳转</p>
          <div class="edu-answer-grid" style="margin-top: 0;">
            <button
              v-for="(q, idx) in attempt.questions"
              :key="q.id"
              type="button"
              :class="{ current: currentIndex === idx, answered: Boolean(answers[String(q.id)]?.trim()) }"
              @click="goQuestion(idx)"
            >
              {{ idx + 1 }}
            </button>
          </div>
          <div class="edu-form-footer" style="border-top: 0; padding-top: 4px;">
            <button type="button" class="edu-btn primary block" :disabled="submitting" @click="confirmOpen = true">
              交卷并计算成绩
            </button>
          </div>
        </EduModal>

        <!-- Submit Confirm Modal -->
        <EduModal v-model:open="confirmOpen" title="确认提交本次答卷" center-spring swipe-to-close :close-disabled="submitting">
          <div class="edu-confirm-icon"><ClipboardCheck :size="26" /></div>
          <p class="edu-confirm-desc">
            共 {{ totalQuestions }} 道题，已回答 <strong>{{ answeredCount }}</strong> 道。
            <span v-if="answeredCount < totalQuestions" style="color: var(--edu-danger); display: block; margin-top: 4px;">
              尚有 {{ totalQuestions - answeredCount }} 道未作答，交卷后未答题将按零分计入。
            </span>
          </p>
          <div class="edu-form-footer" style="border-top: 0;">
            <button type="button" class="edu-btn" @click="confirmOpen = false">返回检查</button>
            <button type="button" class="edu-btn primary" :disabled="submitting" @click="submitExam">
              {{ submitting ? '正在判卷…' : '确认交卷' }}
            </button>
          </div>
        </EduModal>
      </template>
    </div>
  </div>
</template>

<style scoped>
.edu-exam-sheet-mobile-btn {
  display: none;
}
@media (max-width: 900px) {
  .edu-exam-sheet-desktop {
    display: none;
  }
  .edu-exam-sheet-mobile-btn {
    display: inline-flex;
  }
}
</style>
