<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { message } from 'ant-design-vue';
import {
  Check,
  ChevronRight,
  ClipboardCheck,
  LoaderCircle,
  LockKeyhole,
  LogOut,
  RefreshCw,
  ShieldCheck,
} from '@vben/icons';
import {
  EDU_LEVELS,
  eduAssetUrl,
  setWorkerCsrf,
  workerGet,
  workerPost,
  type EduCourse,
  type EduPerson,
  type EduProgress,
  type EduUser,
} from '#/api/edu';
import EduImageLightbox from './components/EduImageLightbox.vue';
import SignaturePad from './components/SignaturePad.vue';
import VideoLessonModal from './components/VideoLessonModal.vue';
import './edu-system.css';

const router = useRouter();
const loading = ref(true);
const errorText = ref('');
const loggedOut = ref(false);
const avatarLightboxOpen = ref(false);

const user = ref<EduUser | null>(null);
const person = ref<EduPerson | null>(null);
const courses = ref<EduCourse[]>([]);

const activeLesson = ref<EduCourse | null>(null);
const signLevel = ref<number | null>(null);
const startingExamLevel = ref<number | null>(null);

const completedCount = computed(() => person.value?.progress.filter((p) => p.completed).length || 0);
const overallPercent = computed(() => Math.round((completedCount.value / 3) * 100));

async function loadWorkspace() {
  loading.value = true;
  errorText.value = '';
  try {
    const me = await workerGet<EduUser>('/auth/me');
    if (me.csrf) setWorkerCsrf(me.csrf);
    if (me.role !== 'worker' || !me.person_id) {
      throw new Error('请扫描安全员为您生成的「工人学习与考试二维码」进入本页面');
    }
    user.value = me;
    const [p, cs] = await Promise.all([
      workerGet<EduPerson>(`/people/${me.person_id}`),
      workerGet<EduCourse[]>('/courses'),
    ]);
    person.value = p;
    courses.value = cs;
  } catch (err: any) {
    errorText.value = err?.message || '工人登录状态已过期，请向安全员重新获取扫码入口';
  } finally {
    loading.value = false;
  }
}

onMounted(loadWorkspace);

function coursesForLevel(progress: EduProgress): EduCourse[] {
  if (progress.video_course_id) {
    const matched = courses.value.filter((c) => c.id === progress.video_course_id);
    if (matched.length) return matched;
  }
  return courses.value.filter((c) => c.level === progress.level);
}

async function startExam(level: number) {
  if (!person.value) return;
  startingExamLevel.value = level;
  try {
    const res = await workerPost<{ id: string }>('/exam/start', {
      enrollment_id: person.value.enrollment_id,
      level,
    });
    await router.push(`/edu-worker/exam/${res.id}`);
  } catch (err: any) {
    message.error(err?.message || '无法开启本级考核');
  } finally {
    startingExamLevel.value = null;
  }
}

async function logoutWorker() {
  try {
    await workerPost('/auth/logout');
  } catch {
    // ignore cleanup failure
  }
  setWorkerCsrf('');
  loggedOut.value = true;
}
</script>

<template>
  <div class="edu-scope" style="min-height: 100dvh; background: var(--edu-bg); padding: 16px 14px 36px;">
    <div style="max-width: 680px; margin: 0 auto;">
      <div v-if="loading" class="edu-panel edu-loading" style="min-height: 240px;">
        <LoaderCircle :size="22" class="edu-spin" />
        <span>正在加载您的三级安全教育任务…</span>
      </div>

      <section v-else-if="loggedOut" class="edu-panel edu-empty">
        <span class="edu-empty-icon"><ShieldCheck :size="26" /></span>
        <h3>您已安全退出个人学习入口</h3>
        <p>如需继续学习、参加考核或手写签字，请重新扫描安全员提供的个人二维码。</p>
      </section>

      <section v-else-if="errorText" class="edu-panel edu-empty">
        <span class="edu-empty-icon"><LockKeyhole :size="26" /></span>
        <h3>入口状态已失效，需重新扫码进入</h3>
        <p>{{ errorText }}</p>
        <button type="button" class="edu-btn primary" @click="loadWorkspace">
          <RefreshCw :size="14" /> 刷新重试
        </button>
      </section>

      <template v-else-if="person">
        <!-- Worker Identity Card -->
        <section class="edu-worker-profile">
          <button
            type="button"
            class="edu-avatar large"
            :style="{ cursor: person.photo_id ? 'zoom-in' : 'default' }"
            @click="person.photo_id && (avatarLightboxOpen = true)"
          >
            <img
              v-if="person.photo_id"
              :src="eduAssetUrl(person.photo_id, { thumbnail: 320, worker: true })"
              :alt="person.name"
            />
            <span v-else>{{ person.name.slice(-2) }}</span>
          </button>

          <div style="flex: 1; min-width: 180px;">
            <span class="edu-eyebrow" style="margin-bottom: 2px;">WORKER TRAINING PORTAL</span>
            <h2 style="margin: 0; font-size: 20px; font-weight: 700;">{{ person.name }}</h2>
            <p class="edu-muted" style="margin: 4px 0 0;">
              {{ person.company }} · {{ person.team }} · {{ person.job }}
            </p>
            <span class="edu-muted edu-mono" style="font-size: 11px;">档案编号：{{ person.code }}</span>
          </div>

          <button type="button" class="edu-btn sm" @click="logoutWorker">
            <LogOut :size="13" /> 退出
          </button>

          <div style="width: 100%; padding-top: 10px; border-top: 1px solid var(--edu-line);">
            <div style="display: flex; justify-content: space-between; font-size: 12px; margin-bottom: 6px;">
              <span>三级教育进度（{{ completedCount }} / 3 级）</span>
              <span :style="{ color: person.complete ? 'var(--edu-success)' : 'var(--edu-primary)' }" style="font-weight: 600;">
                {{ person.complete ? '已全部合格完成' : '按公司 → 项目 → 班组顺序完成' }}
              </span>
            </div>
            <div class="edu-progress-bar">
              <span :style="{ width: `${overallPercent}%` }" />
            </div>
          </div>
        </section>

        <!-- Reminder Strip -->
        <aside v-if="person.status !== 'active'" class="edu-banner error">
          <span>当前人员状态为“已退场”，仅可查阅本人历史记录，无法新开考次或签字。</span>
        </aside>
        <aside v-else-if="!person.complete" class="edu-worker-reminder">
          <ShieldCheck :size="20" style="flex-shrink: 0;" />
          <div>
            <strong style="display: block; font-size: 13.5px; color: var(--edu-ink);">逐级解锁提示</strong>
            <p style="margin: 2px 0 0; font-size: 12px; color: var(--edu-ink-soft);">
              每级需依次完成「视频/课程学习 → 在线答题合格 → 本人手写签字」后，系统自动开放下一级教育。
            </p>
          </div>
        </aside>

        <!-- Three Sequential Level Cards -->
        <div class="edu-worker-level-list">
          <article
            v-for="lv in person.progress"
            :key="lv.level"
            :class="['edu-worker-level', { locked: !lv.unlocked }]"
          >
            <header style="display: flex; align-items: center; gap: 14px;">
              <span class="edu-worker-level-number">0{{ lv.level }}</span>
              <div style="flex: 1; min-width: 0;">
                <h2 style="margin: 0; font-size: 17px; font-weight: 700;">{{ EDU_LEVELS[lv.level - 1] }}</h2>
                <p class="edu-muted" style="margin: 3px 0 0;">
                  {{ lv.completed ? '本级全部要求已达标' : lv.unlocked ? '当前可执行学习与考核' : '完成上一级全部环节后自动解锁' }}
                </p>
              </div>
              <span :class="['edu-badge', lv.completed ? 'green' : lv.unlocked ? 'blue' : '']">
                {{ lv.completed ? '已完成' : lv.unlocked ? '进行中' : '未解锁' }}
              </span>
            </header>

            <template v-if="lv.unlocked">
              <div class="edu-worker-stage-list">
                <span :class="{ done: lv.educated }">
                  <Check v-if="lv.educated" :size="13" /> 1. 培训学习
                </span>
                <i />
                <span :class="{ done: lv.passed }">
                  <Check v-if="lv.passed" :size="13" /> 2. 安全考核
                </span>
                <i />
                <span :class="{ done: lv.signed }">
                  <Check v-if="lv.signed" :size="13" /> 3. 本人签字
                </span>
              </div>

              <!-- Stage 1: Training -->
              <div v-if="!lv.educated" style="display: flex; flex-direction: column; gap: 10px;">
                <button
                  v-for="c in coursesForLevel(lv)"
                  :key="c.id"
                  type="button"
                  class="edu-worker-course-btn"
                  :disabled="person.status !== 'active'"
                  @click="activeLesson = c"
                >
                  <span style="display: grid; place-items: center; width: 38px; height: 38px; border-radius: 9px; background: var(--edu-soft-primary); color: var(--edu-primary); flex-shrink: 0;">
                    <ClipboardCheck :size="18" />
                  </span>
                  <div style="flex: 1; min-width: 0;">
                    <strong style="display: block; font-size: 13.5px;">
                      {{ c.video_id ? '播放本级学习视频' : c.title }}
                    </strong>
                    <small class="edu-muted">
                      {{ c.video_id ? '支持全屏与倍速，播放结尾即记录完成' : `图文自学 · 需学满 ${c.minutes} 分钟` }}
                    </small>
                  </div>
                  <ChevronRight :size="16" style="color: var(--edu-ink-soft);" />
                </button>
                <div v-if="!coursesForLevel(lv).length" class="edu-banner" style="margin-bottom: 0;">
                  {{ lv.video_required ? '本级教育视频尚未上传，请联系安全员。' : '暂无已发布自学课程，请联系安全员安排现场集中培训。' }}
                </div>
              </div>

              <!-- Completed Training / Score / Next Actions -->
              <div style="display: flex; flex-direction: column; gap: 10px; margin-top: 10px;">
                <div v-if="lv.educated" style="font-size: 12.5px; color: var(--edu-primary); font-weight: 500;">
                  {{ lv.video_required ? '✓ 本级安全教育视频已观看完毕' : `✓ 已累计完成本级教育 ${lv.minutes} 分钟` }}
                </div>
                <div v-if="lv.passed" style="font-size: 12.5px; color: var(--edu-success); font-weight: 600;">
                  ✓ 本级考核已合格（{{ lv.score }} 分）
                </div>

                <button
                  v-if="lv.can_exam"
                  type="button"
                  class="edu-btn primary block"
                  :disabled="startingExamLevel === lv.level"
                  @click="startExam(lv.level)"
                >
                  <ClipboardCheck :size="15" /> {{ startingExamLevel === lv.level ? '正在生成试卷…' : '开始本级安全考核' }}
                </button>

                <button
                  v-if="lv.passed && !lv.signed"
                  type="button"
                  class="edu-btn primary block"
                  @click="signLevel = lv.level"
                >
                  <Check :size="15" /> 本人确认成绩并手写签字
                </button>
              </div>
            </template>
          </article>
        </div>
      </template>

      <EduImageLightbox
        v-if="person?.photo_id"
        v-model:open="avatarLightboxOpen"
        :src="eduAssetUrl(person.photo_id, { worker: true })"
        :title="`${person.name} 人员证件照`"
      />

      <VideoLessonModal
        v-if="activeLesson && person"
        :open="Boolean(activeLesson)"
        :course="activeLesson"
        :person="person"
        @close="activeLesson = null"
        @complete="activeLesson = null; loadWorkspace()"
      />

      <SignaturePad
        v-if="signLevel && person"
        :open="Boolean(signLevel)"
        :person="person"
        :level="signLevel"
        @close="signLevel = null"
        @saved="signLevel = null; message.success('本人签字已保存'); loadWorkspace()"
      />
    </div>
  </div>
</template>
