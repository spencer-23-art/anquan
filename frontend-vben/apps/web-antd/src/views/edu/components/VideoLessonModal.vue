<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { ClipboardCheck, Fullscreen, RotateCw } from '@vben/icons';
import { EDU_LEVELS, eduAssetUrl, workerPost, type EduCourse, type EduPerson, type EduStudy } from '#/api/edu';
import EduModal from './EduModal.vue';

const props = defineProps<{
  open: boolean;
  course: EduCourse;
  person: EduPerson;
}>();

const emit = defineEmits<{
  (e: 'close'): void;
  (e: 'complete'): void;
}>();

const router = useRouter();
const videoRef = ref<HTMLVideoElement | null>(null);
const study = ref<EduStudy | null>(null);
const errorText = ref('');
const playbackError = ref('');
const busy = ref(false);
const ended = ref(false);
const mutedAutoplay = ref(false);
const idlePaused = ref(false);
const playbackRate = ref(1);

const SPEED_OPTIONS = [1, 1.25, 1.5, 2];

let endedLock = false;
let maxPos = 0;
let lastInteraction = Date.now();
let heartbeatTimer: number | null = null;
let startPromise: Promise<EduStudy | null> | null = null;

const isVideoCourse = computed(() => Boolean(props.course.video_id));
const done = computed(() => Boolean(study.value?.completed || ended.value));
const textPercent = computed(() => {
  const req = study.value?.required_seconds || 1;
  const act = study.value?.active_seconds || 0;
  return Math.min(100, Math.round((act / req) * 100));
});

function touchInteraction() {
  if (!document.hidden) {
    lastInteraction = Date.now();
    idlePaused.value = false;
  }
}

onMounted(() => {
  startPromise = workerPost<EduStudy>('/study/start', {
    enrollment_id: props.person.enrollment_id,
    course_id: props.course.id,
  })
    .then((s) => {
      study.value = s;
      return s;
    })
    .catch((err: any) => {
      errorText.value = err?.message || '无法初始化学习记录';
      return null;
    });

  document.addEventListener('pointerdown', touchInteraction);
  document.addEventListener('keydown', touchInteraction);
  document.addEventListener('scroll', touchInteraction, true);

  heartbeatTimer = window.setInterval(async () => {
    const s = study.value;
    if (!s || document.hidden) return;
    if (isVideoCourse.value) {
      const v = videoRef.value;
      if (v && !v.paused) {
        await workerPost(`/study/${s.id}/heartbeat`, { active: true }).catch(() => {});
      }
      return;
    }
    const away = Date.now() - lastInteraction > 120_000;
    idlePaused.value = away;
    if (away || s.completed) return;
    try {
      const r = await workerPost<Omit<EduStudy, 'id'>>(`/study/${s.id}/heartbeat`, { active: true });
      study.value = { ...s, ...r };
    } catch (err: any) {
      errorText.value = err?.message || '计时同步失败';
    }
  }, 10_000);

  if (isVideoCourse.value && videoRef.value) {
    const v = videoRef.value;
    const playAttempt = v.play();
    if (playAttempt && typeof playAttempt.catch === 'function') {
      playAttempt.catch(() => {
        v.muted = true;
        mutedAutoplay.value = true;
        void v.play().catch(() => {});
      });
    }
  }
});

onBeforeUnmount(() => {
  if (heartbeatTimer !== null) window.clearInterval(heartbeatTimer);
  document.removeEventListener('pointerdown', touchInteraction);
  document.removeEventListener('keydown', touchInteraction);
  document.removeEventListener('scroll', touchInteraction, true);
});

async function finishVideo(forceAtEnd = false): Promise<boolean> {
  const v = videoRef.value;
  if (!v) return false;
  v.pause();
  endedLock = true;
  ended.value = true;
  let s = study.value;
  if (!s && startPromise) s = await startPromise;
  if (!s) return false;
  const duration = Number.isFinite(v.duration) && v.duration > 0 ? v.duration : 0;
  if (!duration) return false;
  const position = forceAtEnd || v.ended ? duration : Math.max(v.currentTime, maxPos);

  busy.value = true;
  errorText.value = '';
  try {
    const res = await workerPost<EduStudy>(`/study/${s.id}/video-ended`, { duration, position });
    study.value = res;
    return res.completed;
  } catch (err: any) {
    errorText.value = err?.message || '记录视频学习完成失败';
    return false;
  } finally {
    busy.value = false;
  }
}

function onTimeUpdate(ev: Event) {
  const v = ev.currentTarget as HTMLVideoElement;
  if (!endedLock && v.currentTime > maxPos) {
    maxPos = v.currentTime;
  }
}

function onSeeked(ev: Event) {
  const v = ev.currentTarget as HTMLVideoElement;
  if (v.currentTime > maxPos) maxPos = v.currentTime;
  if (Number.isFinite(v.duration) && v.duration > 0 && v.currentTime >= v.duration - 0.8) {
    void finishVideo(true);
  }
}

function onPlay(ev: Event) {
  playbackError.value = '';
  if (endedLock) {
    const v = ev.currentTarget as HTMLVideoElement;
    v.pause();
    if (Number.isFinite(v.duration) && v.duration > 0) {
      v.currentTime = v.duration;
    }
  }
}

function replayVideo() {
  endedLock = false;
  maxPos = 0;
  ended.value = false;
  if (videoRef.value) {
    videoRef.value.currentTime = 0;
    void videoRef.value.play().catch(() => {});
  }
}

function unmuteVideo() {
  if (videoRef.value) {
    videoRef.value.muted = false;
    void videoRef.value.play().catch(() => {});
  }
  mutedAutoplay.value = false;
}

function setSpeed(rate: number) {
  playbackRate.value = rate;
  if (videoRef.value) videoRef.value.playbackRate = rate;
}

function enterFullscreen() {
  const v = videoRef.value as any;
  if (!v) return;
  if (v.requestFullscreen) {
    void v.requestFullscreen().catch(() => {});
  } else if (v.webkitEnterFullscreen) {
    v.webkitEnterFullscreen();
  }
}

async function startLevelExam() {
  if (!study.value?.completed && !(await finishVideo(true))) return;
  busy.value = true;
  errorText.value = '';
  try {
    const exam = await workerPost<{ id: string }>('/exam/start', {
      enrollment_id: props.person.enrollment_id,
      level: props.course.level,
    });
    emit('close');
    await router.push('/edu-worker/exam/' + exam.id);
  } catch (err: any) {
    errorText.value = err?.message || '进入考试失败';
    busy.value = false;
  }
}
</script>

<template>
  <EduModal
    :open="open"
    :title="course.title"
    :eyebrow="EDU_LEVELS[course.level - 1]"
    wide
    swipe-to-close
    :close-disabled="busy"
    @close="emit('close')"
  >
    <div style="display: flex; align-items: center; gap: 10px; margin-bottom: 12px; flex-wrap: wrap;">
      <span class="edu-badge blue">{{ EDU_LEVELS[course.level - 1] }}</span>
      <span class="edu-muted" v-if="isVideoCourse">
        {{ done ? '视频已播放完毕，可开始本级考核' : '边加载边播放 · 允许拖动快进，播完自动进入答题' }}
      </span>
      <span class="edu-muted" v-else>要求学时 {{ course.minutes }} 分钟</span>
    </div>

    <template v-if="isVideoCourse">
      <video
        ref="videoRef"
        class="edu-course-video"
        controls
        autoplay
        playsinline
        webkit-playsinline="true"
        x5-playsinline="true"
        preload="auto"
        :src="eduAssetUrl(course.video_id, { worker: true })"
        @timeupdate="onTimeUpdate"
        @seeked="onSeeked"
        @play="onPlay"
        @ended="finishVideo(true)"
        @error="playbackError = '视频暂时无法播放，请退出后重新进入再试。'"
      />

      <div class="edu-video-playback-bar">
        <div class="edu-video-speed-group">
          <span class="edu-muted">倍速</span>
          <div class="edu-video-speed-pills">
            <button
              v-for="r in SPEED_OPTIONS"
              :key="r"
              type="button"
              :class="['edu-speed-pill', { active: playbackRate === r }]"
              @click="setSpeed(r)"
            >
              {{ r }}x
            </button>
          </div>
        </div>
        <button type="button" class="edu-btn sm" @click="enterFullscreen">
          <Fullscreen :size="14" /> 全屏播放
        </button>
      </div>

      <div v-if="mutedAutoplay && !done" class="edu-banner" style="margin-top: 12px; justify-content: space-between;">
        <span>当前为静音自动播放模式</span>
        <button type="button" class="edu-btn sm primary" @click="unmuteVideo">开启声音</button>
      </div>
      <div v-if="playbackError" class="edu-form-error" style="margin-top: 12px;">{{ playbackError }}</div>
    </template>

    <template v-else>
      <div style="max-height: 300px; overflow-y: auto; white-space: pre-wrap; border-radius: 10px; border: 1px solid var(--edu-line); background: var(--edu-surface-alt); padding: 14px; font-size: 13.5px; line-height: 1.75;">
        {{ course.content }}
      </div>
      <div class="edu-upload-meter" style="margin-top: 14px;">
        <div style="display: flex; justify-content: space-between; font-size: 12px; margin-bottom: 8px;">
          <span>已学习 {{ Math.floor((study?.active_seconds || 0) / 60) }} 分 {{ (study?.active_seconds || 0) % 60 }} 秒</span>
          <span class="edu-muted">{{ study?.completed ? '已达到要求学时' : '保持页面在前台自动记录' }}</span>
        </div>
        <div class="edu-progress-bar">
          <span :style="{ width: `${textPercent}%` }" />
        </div>
      </div>
      <div v-if="idlePaused" class="edu-banner" style="justify-content: space-between;">
        <span>长时间无操作，学习计时已暂停</span>
        <button type="button" class="edu-btn sm primary" @click="touchInteraction">继续学习</button>
      </div>
    </template>

    <div v-if="errorText" class="edu-form-error" style="margin-top: 12px;">{{ errorText }}</div>

    <div class="edu-form-footer">
      <button type="button" class="edu-btn" @click="emit('close')">稍后继续</button>
      <button v-if="isVideoCourse && done" type="button" class="edu-btn" @click="replayVideo">
        <RotateCw :size="14" /> 重新观看
      </button>
      <button
        v-if="isVideoCourse"
        type="button"
        class="edu-btn primary"
        :disabled="!done || busy"
        @click="startLevelExam"
      >
        <ClipboardCheck :size="15" /> {{ busy ? '正在准备考卷…' : '开始本级答题' }}
      </button>
      <button
        v-else
        type="button"
        class="edu-btn primary"
        :disabled="!study?.completed"
        @click="emit('complete')"
      >
        完成课程并返回
      </button>
    </div>
  </EduModal>
</template>
