<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { message } from 'ant-design-vue';
import {
  ArrowUpToLine,
  BookOpenText,
  Check,
  Download,
  ExternalLink,
  Eye,
  Fullscreen,
  Plus,
  RefreshCw,
  ShieldCheck,
  SquarePen,
  Trash2,
} from '@vben/icons';
import { useUserStore } from '@vben/stores';
import { canEditEdu } from '#/api/fieldwork';
import {
  EDU_LEVELS,
  compressPhotoToLimit,
  eduAreaFilter,
  eduAssetUrl,
  eduGet,
  eduPost,
  eduPut,
  eduUploadWithProgress,
  fetchEduAreas,
  formatBytes,
  formatEduAreaScopeLabel,
  formatEduDate,
  syncEduAreaFilterWithContext,
  triggerEduDownload,
  type EduAreaContext,
  type EduAttendee,
  type EduCourse,
  type EduEvent,
  type EduInvite,
  type EduLevelVideoItem,
  type EduPersonOption,
  type EduUploadProgress,
} from '#/api/edu';
import EduImageLightbox from './components/EduImageLightbox.vue';
import EduModal from './components/EduModal.vue';
import EduSlidingTabs from './components/EduSlidingTabs.vue';
import QrCodeModal from './components/QrCodeModal.vue';
import './edu-system.css';

const route = useRoute();
const router = useRouter();
const userStore = useUserStore();

const activeTab = ref<'videos' | 'events' | 'courses'>('videos');
const levelFilter = ref<number>(0);
const loading = ref(false);
const errorText = ref('');

const levelVideos = ref<EduLevelVideoItem[]>([]);
const courses = ref<EduCourse[]>([]);
const events = ref<EduEvent[]>([]);
const peopleOptions = ref<EduPersonOption[]>([]);
const areaContext = ref<EduAreaContext | null>(null);

// Video upload tracking
const videoUploadBusyLevel = ref<number | null>(null);
const videoUploadProgress = ref<EduUploadProgress | null>(null);
const videoUploadFileName = ref('');
const activeVideoUploadLevel = ref<number>(1);
const videoFileInputRef = ref<HTMLInputElement | null>(null);

// Video preview modal
const previewCourse = ref<EduCourse | null>(null);
const previewVideoRef = ref<HTMLVideoElement | null>(null);
const playbackRate = ref(1);

// Event create modal
const newEventOpen = ref(false);
const eventSaving = ref(false);
const eventForm = reactive({
  level: 1,
  area_id: undefined as number | undefined,
  title: '',
  trainer: '',
  location: '现场会议室',
  starts_at: '',
  minutes: 30,
  content: '',
  enrollment_ids: [] as number[],
});

// Event detail drawer
const selectedEventId = ref<number | null>(null);
const eventDetailOpen = ref(false);
const eventActionBusy = ref(false);
const confirmActualTraining = ref(false);
const proofIds = ref<string[]>([]);
const proofInputRef = ref<HTMLInputElement | null>(null);

// Proof lightbox
const lightboxOpen = ref(false);
const lightboxSrc = ref('');
const lightboxTitle = ref('');

// Backfill checkin modal
const backfillOpen = ref(false);
const backfillEnrollmentId = ref<number | null>(null);
const backfillActualAt = ref('');
const backfillNote = ref('');

// Checkin QR
const qrOpen = ref(false);
const qrTitle = ref('');
const qrSubtitle = ref('');
const qrUrl = ref('');
const qrExpires = ref('');
const qrLoading = ref(false);
const qrEventId = ref<number | null>(null);

// Course create/edit modal
const courseModalOpen = ref(false);
const editingCourseId = ref<number | null>(null);
const courseSaving = ref(false);
const courseVideoProgress = ref<EduUploadProgress | null>(null);
const courseVideoInputRef = ref<HTMLInputElement | null>(null);
const courseForm = reactive({
  title: '',
  level: 1,
  minutes: 10,
  content: '',
  video_id: '' as string,
  published: true,
});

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

const visibleLevelVideos = computed(() =>
  levelVideos.value.filter((item) => !levelFilter.value || item.level === levelFilter.value),
);
const visibleEvents = computed(() =>
  events.value.filter((item) => !levelFilter.value || item.level === levelFilter.value),
);
const visibleCourses = computed(() =>
  courses.value.filter((item) => !levelFilter.value || item.level === levelFilter.value),
);
const selectedEvent = computed(() => events.value.find((e) => e.id === selectedEventId.value) || null);

const mainTabs = computed(() => [
  { key: 'videos', label: '三级教育视频', count: levelVideos.value.filter((v) => v.course).length },
  { key: 'events', label: '现场集中培训', count: visibleEvents.value.length },
  { key: 'courses', label: '教育课程库', count: visibleCourses.value.length },
]);

const levelTabs = [
  { key: '0', label: '全部级别' },
  { key: '1', label: '一级 · 公司' },
  { key: '2', label: '二级 · 项目' },
  { key: '3', label: '三级 · 班组' },
];

function nowLocalInput(): string {
  const dt = new Date();
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${dt.getFullYear()}-${pad(dt.getMonth() + 1)}-${pad(dt.getDate())}T${pad(dt.getHours())}:${pad(dt.getMinutes())}`;
}

async function loadAll() {
  loading.value = true;
  errorText.value = '';
  try {
    const areas = await fetchEduAreas();
    areaContext.value = areas;
    const activeArea = syncEduAreaFilterWithContext(areas);
    const qs = activeArea !== 0 ? `?area_id=${activeArea}` : '';
    const [lv, cs, evs, pOpts] = await Promise.all([
      eduGet<EduLevelVideoItem[]>('/level-videos'),
      eduGet<EduCourse[]>('/courses'),
      eduGet<EduEvent[]>(`/events${qs}`),
      canEdit.value ? eduGet<{ items: EduPersonOption[] }>(`/people-options${qs}`) : Promise.resolve({ items: [] }),
    ]);
    levelVideos.value = lv;
    courses.value = cs;
    events.value = evs;
    peopleOptions.value = pOpts.items;
  } catch (err: any) {
    errorText.value = err?.message || '培训数据加载失败';
  } finally {
    loading.value = false;
  }
}

watch(
  () => [route.query.tab, route.query.new],
  ([tab, isNew]) => {
    if (tab === 'events' || tab === 'courses' || tab === 'videos') activeTab.value = tab;
    if (isNew === '1') {
      activeTab.value = 'events';
      if (canEdit.value) openNewEvent();
      const { new: _, ...rest } = route.query;
      void router.replace({ query: rest });
    }
  },
  { immediate: true },
);

onMounted(loadAll);

function triggerLevelVideoUpload(level: number) {
  activeVideoUploadLevel.value = level;
  videoFileInputRef.value?.click();
}

async function onLevelVideoSelected(ev: Event) {
  const input = ev.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = '';
  if (!file) return;

  const level = activeVideoUploadLevel.value;
  videoUploadBusyLevel.value = level;
  videoUploadFileName.value = file.name;
  videoUploadProgress.value = { loaded: 0, total: file.size, percent: 0 };

  try {
    const uploaded = await eduUploadWithProgress(
      file,
      'video',
      (p) => { videoUploadProgress.value = p; },
      undefined,
      file.name,
    );
    await eduPut(`/level-videos/${level}`, {
      title: `${EDU_LEVELS[level - 1]}视频培训`,
      video_id: uploaded.id,
      minutes: 10,
      content: `${EDU_LEVELS[level - 1]}视频安全教育课程（播放完成即可参加本级考试）。`,
    });
    message.success(`${EDU_LEVELS[level - 1]}视频已上传并上线`);
    await loadAll();
  } catch (err: any) {
    message.error(err?.message || '视频上传失败');
  } finally {
    videoUploadBusyLevel.value = null;
    videoUploadProgress.value = null;
  }
}

function openNewEvent() {
  eventForm.level = levelFilter.value || 1;
  eventForm.area_id = eduAreaFilter.value > 0 ? eduAreaFilter.value : (defaultAreaId.value ?? undefined);
  eventForm.title = '';
  eventForm.trainer = userStore.userInfo?.realName || '安全员';
  eventForm.location = '现场会议室';
  eventForm.starts_at = nowLocalInput();
  eventForm.minutes = 30;
  eventForm.content = '';
  eventForm.enrollment_ids = [];
  newEventOpen.value = true;
}

function toggleEventAttendee(enrId: number, checked: boolean) {
  if (checked) {
    if (!eventForm.enrollment_ids.includes(enrId)) eventForm.enrollment_ids.push(enrId);
  } else {
    eventForm.enrollment_ids = eventForm.enrollment_ids.filter((x) => x !== enrId);
  }
}

async function createEvent() {
  if (eventForm.title.trim().length < 2 || eventForm.content.trim().length < 10) {
    message.warning('请填写场次标题（≥2字）和培训内容摘要（≥10字）');
    return;
  }
  eventSaving.value = true;
  try {
    const out = await eduPost<{ id: number }>('/events', {
      ...eventForm,
      area_id: eventForm.area_id ?? null,
      title: eventForm.title.trim(),
      trainer: eventForm.trainer.trim() || '安全员',
      location: eventForm.location.trim() || '现场会议室',
      content: eventForm.content.trim(),
    });
    newEventOpen.value = false;
    message.success('现场培训场次已创建');
    await loadAll();
    selectedEventId.value = out.id;
    confirmActualTraining.value = false;
    proofIds.value = [];
    eventDetailOpen.value = true;
  } catch (err: any) {
    message.error(err?.message || '创建培训场次失败');
  } finally {
    eventSaving.value = false;
  }
}

function openEventDetail(eventRow: EduEvent) {
  selectedEventId.value = eventRow.id;
  confirmActualTraining.value = false;
  proofIds.value = [...(eventRow.proof_ids || [])];
  eventDetailOpen.value = true;
}

async function checkinAttendee(att: EduAttendee) {
  if (!selectedEvent.value) return;
  eventActionBusy.value = true;
  try {
    await eduPost(`/events/${selectedEvent.value.id}/checkin`, { enrollment_id: att.enrollment_id });
    message.success(`${att.name} 已签到`);
    await loadAll();
  } catch (err: any) {
    message.error(err?.message || '签到失败');
  } finally {
    eventActionBusy.value = false;
  }
}

function openBackfill(att: EduAttendee) {
  backfillEnrollmentId.value = att.enrollment_id;
  backfillActualAt.value = selectedEvent.value
    ? formatEduDate(selectedEvent.value.starts_at, true).replace(' ', 'T')
    : nowLocalInput();
  backfillNote.value = '';
  backfillOpen.value = true;
}

async function submitBackfill() {
  if (!selectedEvent.value || !backfillEnrollmentId.value) return;
  if (!backfillActualAt.value || backfillNote.value.trim().length < 5) {
    message.warning('补录请填写实际签到时间及至少 5 字的情况说明');
    return;
  }
  eventActionBusy.value = true;
  try {
    await eduPost(`/events/${selectedEvent.value.id}/checkin`, {
      enrollment_id: backfillEnrollmentId.value,
      actual_at: backfillActualAt.value,
      note: backfillNote.value.trim(),
    });
    backfillOpen.value = false;
    message.success('补录签到已完成');
    await loadAll();
  } catch (err: any) {
    message.error(err?.message || '补录失败');
  } finally {
    eventActionBusy.value = false;
  }
}

async function onProofSelected(ev: Event) {
  const input = ev.target as HTMLInputElement;
  const files = Array.from(input.files || []);
  input.value = '';
  if (!files.length) return;
  eventActionBusy.value = true;
  try {
    for (const file of files) {
      const compressed = await compressPhotoToLimit(file, 200 * 1024);
      const uploaded = await eduUploadWithProgress(compressed, 'proof', undefined, undefined, 'proof.jpg');
      proofIds.value.push(uploaded.id);
    }
    message.success('现场照片已上传');
  } catch (err: any) {
    message.error(err?.message || '照片上传失败');
  } finally {
    eventActionBusy.value = false;
  }
}

async function completeEvent() {
  if (!selectedEvent.value) return;
  if (!confirmActualTraining.value) {
    message.warning('请勾选确认实际开展了本次现场培训');
    return;
  }
  eventActionBusy.value = true;
  try {
    await eduPost(`/events/${selectedEvent.value.id}/complete`, {
      proof_ids: proofIds.value,
      confirm_actual_training: true,
    });
    message.success('本场培训已办结并写入参训人员教育档案');
    await loadAll();
  } catch (err: any) {
    message.error(err?.message || '办结培训失败');
  } finally {
    eventActionBusy.value = false;
  }
}

async function exportEventDocx() {
  if (!selectedEvent.value) return;
  eventActionBusy.value = true;
  try {
    const out = await eduPost<{ url: string; name: string }>('/exports', {
      kind: 'event',
      event_id: selectedEvent.value.id,
    });
    triggerEduDownload(out.url, out.name);
    message.success('培训签到 Word 文档已生成');
  } catch (err: any) {
    message.error(err?.message || '导出 Word 失败');
  } finally {
    eventActionBusy.value = false;
  }
}

async function openCheckinQr(eventId: number, title: string) {
  qrEventId.value = eventId;
  qrTitle.value = `${title} · 现场签到二维码`;
  qrSubtitle.value = '参训工人扫描后即可提交本人现场签到（开课前 15 分钟至开课后 5 分钟有效）';
  qrLoading.value = true;
  qrOpen.value = true;
  try {
    const invite = await eduPost<EduInvite>('/invitations', { kind: 'checkin', event_id: eventId });
    qrUrl.value = invite.url;
    qrExpires.value = invite.expires_at;
  } catch (err: any) {
    message.error(err?.message || '生成签到二维码失败');
    qrOpen.value = false;
  } finally {
    qrLoading.value = false;
  }
}

function openCreateCourse() {
  editingCourseId.value = null;
  courseForm.title = '';
  courseForm.level = levelFilter.value || 1;
  courseForm.minutes = 10;
  courseForm.content = '';
  courseForm.video_id = '';
  courseForm.published = true;
  courseModalOpen.value = true;
}

function openEditCourse(c: EduCourse) {
  editingCourseId.value = c.id;
  courseForm.title = c.title;
  courseForm.level = c.level;
  courseForm.minutes = c.minutes;
  courseForm.content = c.content;
  courseForm.video_id = c.video_id || '';
  courseForm.published = c.published;
  courseModalOpen.value = true;
}

async function onCourseVideoSelected(ev: Event) {
  const input = ev.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = '';
  if (!file) return;
  courseVideoProgress.value = { loaded: 0, total: file.size, percent: 0 };
  try {
    const out = await eduUploadWithProgress(file, 'video', (p) => { courseVideoProgress.value = p; }, undefined, file.name);
    courseForm.video_id = out.id;
    message.success('课程视频已上传');
  } catch (err: any) {
    message.error(err?.message || '上传视频失败');
  } finally {
    courseVideoProgress.value = null;
  }
}

async function saveCourse() {
  if (courseForm.title.trim().length < 2 || courseForm.content.trim().length < 10) {
    message.warning('课程标题至少 2 字，课程正文内容至少 10 字');
    return;
  }
  courseSaving.value = true;
  try {
    const payload = {
      title: courseForm.title.trim(),
      level: courseForm.level,
      minutes: courseForm.minutes,
      content: courseForm.content.trim(),
      video_id: courseForm.video_id || null,
      published: courseForm.published,
    };
    if (editingCourseId.value) {
      await eduPut(`/courses/${editingCourseId.value}`, payload);
      message.success('课程已更新');
    } else {
      await eduPost('/courses', payload);
      message.success('课程已创建');
    }
    courseModalOpen.value = false;
    await loadAll();
  } catch (err: any) {
    message.error(err?.message || '保存课程失败');
  } finally {
    courseSaving.value = false;
  }
}

function openPreviewCourse(c: EduCourse) {
  playbackRate.value = 1;
  previewCourse.value = c;
}

function setPreviewSpeed(rate: number) {
  playbackRate.value = rate;
  if (previewVideoRef.value) previewVideoRef.value.playbackRate = rate;
}

function togglePreviewFullscreen() {
  const v = previewVideoRef.value as any;
  if (!v) return;
  if (v.requestFullscreen) void v.requestFullscreen().catch(() => {});
  else if (v.webkitEnterFullscreen) v.webkitEnterFullscreen();
}

function eventCheckedCount(e: EduEvent) {
  return e.attendees.filter((a) => Boolean(a.checked_in_at)).length;
}
</script>

<template>
  <div class="edu-scope">
    <div class="edu-page-shell">
      <input ref="videoFileInputRef" type="file" accept="video/mp4" style="display: none" @change="onLevelVideoSelected" />

      <header class="edu-page-head">
        <div>
          <span class="edu-eyebrow">THREE-LEVEL EDUCATION</span>
          <h1>三级安全教育</h1>
          <p>公司级、项目级、班组级教育视频配置、现场集中培训组织与图文课程库</p>
          <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-top: 6px;">
            <span v-if="areaScopeLabel" class="edu-badge blue">区域：{{ areaScopeLabel }}</span>
            <span v-if="!canEdit" class="edu-badge amber">只读查看模式</span>
          </div>
        </div>
        <div class="edu-page-actions">
          <button v-if="canEdit" type="button" class="edu-btn" @click="openCreateCourse">
            <Plus :size="14" /> 新建课程
          </button>
          <button v-if="canEdit" type="button" class="edu-btn primary" @click="openNewEvent">
            <Plus :size="14" /> 安排现场培训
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
          <p style="margin: 3px 0 0;">当前账号暂未绑定负责区域，无法查看其他区域的现场培训场次；公共三级视频与课程可正常查阅。</p>
        </div>
      </aside>

      <!-- Hero Banner -->
      <section class="edu-education-banner">
        <div class="edu-education-banner-icon">
          <ShieldCheck :size="26" />
        </div>
        <div style="flex: 1; min-width: 220px;">
          <h2>线上视频 + 线下签到双轨推进</h2>
          <p>每一级上传 MP4 视频后工人即可扫码观看并触发考试；线下集中培训支持二维码签到与 Word 记录导出。</p>
        </div>
        <span class="edu-badge blue">THREE-LEVEL EDUCATION</span>
      </section>

      <div v-if="errorText" class="edu-banner error">{{ errorText }}</div>

      <!-- Dual Sliding Tabs Strip -->
      <div class="edu-training-tabs">
        <EduSlidingTabs
          :value="activeTab"
          :items="mainTabs"
          aria-label="教育模块切换"
          @change="(k) => (activeTab = k as 'videos' | 'events' | 'courses')"
        />
        <EduSlidingTabs
          :value="String(levelFilter)"
          :items="levelTabs"
          aria-label="按教育级别过滤"
          @change="(k) => (levelFilter = Number(k))"
        />
      </div>

      <!-- Tab 1: Three-level MP4 Videos -->
      <template v-if="activeTab === 'videos'">
        <div v-if="loading && !levelVideos.length" class="edu-loading">正在加载三级视频配置…</div>
        <div v-else class="edu-level-video-grid">
          <article v-for="item in visibleLevelVideos" :key="item.level" class="edu-panel edu-level-video-card">
            <div style="display: flex; align-items: center; gap: 12px; margin-bottom: 14px;">
              <div :class="['edu-level-symbol', { complete: Boolean(item.course?.video_id) }]">
                0{{ item.level }}
              </div>
              <div style="flex: 1; min-width: 0;">
                <h2 style="margin: 0; font-size: 16px;">{{ EDU_LEVELS[item.level - 1] }}</h2>
                <span class="edu-muted">{{ item.course ? item.course.title : '暂未配置官方教育视频' }}</span>
              </div>
              <span :class="['edu-badge', item.course?.video_id ? 'green' : '']">
                {{ item.course?.video_id ? '已上线' : '未上传' }}
              </span>
            </div>

            <video
              v-if="item.course?.video_id"
              controls
              playsinline
              preload="metadata"
              class="edu-course-video"
              :src="eduAssetUrl(item.course.video_id)"
            />
            <div v-else class="edu-level-video-empty">
              <BookOpenText :size="24" />
              <span>暂未上传本级 MP4 安全教育视频</span>
            </div>

            <div v-if="videoUploadBusyLevel === item.level && videoUploadProgress" class="edu-upload-meter">
              <div style="display: flex; justify-content: space-between; font-size: 12px; margin-bottom: 6px;">
                <span style="overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 180px;">{{ videoUploadFileName }}</span>
                <strong>{{ videoUploadProgress.percent }}%</strong>
              </div>
              <div class="edu-progress-bar">
                <span :style="{ width: `${videoUploadProgress.percent}%` }" />
              </div>
              <div class="edu-muted" style="margin-top: 4px; font-size: 11px;">
                {{ formatBytes(videoUploadProgress.loaded) }} / {{ formatBytes(videoUploadProgress.total) }}
              </div>
            </div>

            <div style="display: flex; gap: 8px; margin-top: 14px; flex-wrap: wrap;">
              <button
                v-if="canEdit"
                type="button"
                class="edu-btn primary sm"
                :disabled="videoUploadBusyLevel !== null"
                @click="triggerLevelVideoUpload(item.level)"
              >
                <ArrowUpToLine :size="13" />
                {{ item.course?.video_id ? '替换本级 MP4' : '上传本级 MP4' }}
              </button>
              <button
                v-if="item.course"
                type="button"
                class="edu-btn sm"
                @click="openPreviewCourse(item.course)"
              >
                <Eye :size="13" /> 全屏预览
              </button>
            </div>
          </article>
        </div>
      </template>

      <!-- Tab 2: Field Training Events Grid -->
      <template v-else-if="activeTab === 'events'">
        <div v-if="!visibleEvents.length" class="edu-panel edu-empty">
          <span class="edu-empty-icon"><BookOpenText :size="24" /></span>
          <h3>暂无现场集中培训场次</h3>
          <p>{{ canEdit ? '点击右上角“安排现场培训”组织工人面对面教育并生成签到码。' : '当前所属区域下暂无现场培训场次记录。' }}</p>
        </div>
        <div v-else class="edu-event-grid">
          <article v-for="ev in visibleEvents" :key="ev.id" class="edu-event-card">
            <div style="display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap;">
              <div style="display: flex; align-items: center; gap: 6px; flex-wrap: wrap;">
                <span class="edu-badge blue">{{ EDU_LEVELS[ev.level - 1] }}</span>
                <span v-if="ev.area_name" class="edu-badge green">{{ ev.area_name }}</span>
              </div>
              <span :class="['edu-badge', ev.status === 'completed' ? 'green' : 'amber']">
                {{ ev.status === 'completed' ? '已办结入档' : '进行中' }}
              </span>
            </div>
            <h2 style="margin: 2px 0 0; font-size: 16px; font-weight: 700;">{{ ev.title }}</h2>
            <p class="edu-muted" style="margin: 0; line-height: 1.55; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;">
              {{ ev.content }}
            </p>
            <div style="display: flex; flex-wrap: wrap; gap: 10px; font-size: 11.5px; color: var(--edu-ink-soft);">
              <span>讲师：{{ ev.trainer }}</span>
              <span>地点：{{ ev.location }}</span>
              <span>时长：{{ ev.minutes }}分钟</span>
            </div>
            <div style="margin-top: 4px;">
              <div style="display: flex; justify-content: space-between; font-size: 11.5px; margin-bottom: 5px;">
                <span>已签到 {{ eventCheckedCount(ev) }} / {{ ev.attendees.length }} 人</span>
                <span class="edu-muted">{{ formatEduDate(ev.starts_at, true) }}</span>
              </div>
              <div class="edu-progress-bar">
                <span :style="{ width: ev.attendees.length ? `${Math.round((eventCheckedCount(ev) / ev.attendees.length) * 100)}%` : '0%' }" />
              </div>
            </div>
            <footer style="display: flex; align-items: center; justify-content: space-between; gap: 8px; padding-top: 10px; border-top: 1px solid var(--edu-line); margin-top: auto;">
              <button
                v-if="ev.status === 'scheduled' && canEdit"
                type="button"
                class="edu-btn sm"
                @click="openCheckinQr(ev.id, ev.title)"
              >
                <ExternalLink :size="13" /> 签到码
              </button>
              <button type="button" class="edu-btn primary sm" style="margin-left: auto;" @click="openEventDetail(ev)">
                {{ canEdit ? (ev.status === 'scheduled' ? '组织签到 / 办结' : '查看详情 / 导出') : '查看详情' }}
              </button>
            </footer>
          </article>
        </div>
      </template>

      <!-- Tab 3: Courses Library Grid -->
      <template v-else>
        <div v-if="!visibleCourses.length" class="edu-panel edu-empty">
          <span class="edu-empty-icon"><BookOpenText :size="24" /></span>
          <h3>暂无图文或视频课程</h3>
          <p>{{ canEdit ? '点击右上角“新建课程”上传文字讲义或教学视频。' : '当前暂未发布图文或视频课程。' }}</p>
        </div>
        <div v-else class="edu-course-grid">
          <article v-for="c in visibleCourses" :key="c.id" class="edu-course-card">
            <div :class="['edu-course-visual', `level-${c.level}`]">
              <span>0{{ c.level }}</span>
              <BookOpenText :size="36" />
              <small>{{ EDU_LEVELS[c.level - 1] }}</small>
            </div>
            <div class="edu-course-body">
              <div style="display: flex; align-items: center; justify-content: space-between;">
                <span :class="['edu-badge', c.video_id ? 'blue' : '']">{{ c.video_id ? '视频课' : '图文课' }}</span>
                <span :class="['edu-badge', c.published ? 'green' : '']">{{ c.published ? '已发布' : '草稿' }}</span>
              </div>
              <h2 style="margin: 4px 0 0; font-size: 15.5px; font-weight: 700;">{{ c.title }}</h2>
              <p class="edu-muted" style="margin: 0; line-height: 1.6; flex: 1; display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden;">
                {{ c.content }}
              </p>
              <footer style="display: flex; align-items: center; justify-content: space-between; padding-top: 10px; border-top: 1px solid var(--edu-line);">
                <span class="edu-muted">建议学时 {{ c.minutes }} 分钟</span>
                <div style="display: flex; gap: 6px;">
                  <button type="button" class="edu-btn sm" @click="openPreviewCourse(c)">
                    <Eye :size="13" /> 预览
                  </button>
                  <button v-if="canEdit" type="button" class="edu-btn sm" @click="openEditCourse(c)">
                    <SquarePen :size="13" /> 编辑
                  </button>
                </div>
              </footer>
            </div>
          </article>
        </div>
      </template>

      <!-- Modals & Drawers -->
      <EduModal
        :open="Boolean(previewCourse)"
        :title="previewCourse?.title || '课程预览'"
        :eyebrow="previewCourse ? EDU_LEVELS[previewCourse.level - 1] : ''"
        wide
        swipe-to-close
        @close="previewCourse = null"
      >
        <template v-if="previewCourse">
          <template v-if="previewCourse.video_id">
            <video
              ref="previewVideoRef"
              class="edu-course-video"
              controls
              playsinline
              :src="eduAssetUrl(previewCourse.video_id)"
            />
            <div class="edu-video-playback-bar">
              <div class="edu-video-speed-group">
                <span class="edu-muted">倍速</span>
                <div class="edu-video-speed-pills">
                  <button
                    v-for="r in [1, 1.25, 1.5, 2]"
                    :key="r"
                    type="button"
                    :class="['edu-speed-pill', { active: playbackRate === r }]"
                    @click="setPreviewSpeed(r)"
                  >
                    {{ r }}x
                  </button>
                </div>
              </div>
              <button type="button" class="edu-btn sm" @click="togglePreviewFullscreen">
                <Fullscreen :size="14" /> 全屏播放
              </button>
            </div>
          </template>
          <div style="margin-top: 14px; padding: 14px; border-radius: 10px; border: 1px solid var(--edu-line); background: var(--edu-surface-alt); white-space: pre-wrap; font-size: 13.5px; line-height: 1.75; max-height: 280px; overflow: auto;">
            {{ previewCourse.content }}
          </div>
        </template>
      </EduModal>

      <!-- Create Event Modal -->
      <EduModal v-model:open="newEventOpen" title="安排现场集中培训" wide frosted-sheet swipe-to-close :close-disabled="eventSaving">
        <form @submit.prevent="createEvent">
          <div class="edu-form-grid">
            <div class="edu-field">
              <div class="edu-field-control label-raised">
                <select v-model.number="eventForm.level">
                  <option v-for="(lv, idx) in EDU_LEVELS" :key="lv" :value="idx + 1">{{ lv }}</option>
                </select>
                <label>教育级别</label>
              </div>
            </div>
            <div v-if="areaOptions.length > 0" class="edu-field">
              <div class="edu-field-control label-raised">
                <select :value="eventForm.area_id ?? ''" @change="eventForm.area_id = ($event.target as HTMLSelectElement).value ? Number(($event.target as HTMLSelectElement).value) : undefined">
                  <option value="">{{ defaultAreaId ? '默认归属主区域' : '暂不指定区域' }}</option>
                  <option v-for="a in areaOptions" :key="a.id" :value="a.id">{{ a.full_name }}</option>
                </select>
                <label>所属区域</label>
              </div>
            </div>
            <div class="edu-field">
              <div class="edu-field-control">
                <input v-model="eventForm.title" placeholder="例如：高处作业与防坠落交底培训" required />
                <label>场次标题 *</label>
              </div>
            </div>
            <div class="edu-field">
              <div class="edu-field-control">
                <input v-model="eventForm.trainer" placeholder="授课讲师姓名" />
                <label>培训讲师</label>
              </div>
            </div>
            <div class="edu-field">
              <div class="edu-field-control">
                <input v-model="eventForm.location" placeholder="现场会议室 / 施工区" />
                <label>培训地点</label>
              </div>
            </div>
            <div class="edu-field">
              <div class="edu-field-control label-raised">
                <input v-model="eventForm.starts_at" type="datetime-local" />
                <label>开课时间</label>
              </div>
            </div>
            <div class="edu-field">
              <div class="edu-field-control">
                <input v-model.number="eventForm.minutes" type="number" min="5" max="480" />
                <label>学时（分钟）</label>
              </div>
            </div>
            <div class="edu-field span-2">
              <div class="edu-field-control edu-textarea-control">
                <textarea v-model="eventForm.content" rows="3" placeholder="请填写本次线下培训的核心安全交底内容（不少于 10 字）" required />
                <label>培训内容摘要 *</label>
              </div>
            </div>
          </div>

          <div style="margin-bottom: 12px;">
            <strong style="display: block; font-size: 12.5px; margin-bottom: 8px;">参训人员名单（已选 {{ eventForm.enrollment_ids.length }} 人）</strong>
            <div style="max-height: 160px; overflow: auto; border: 1px solid var(--edu-line); border-radius: 10px; padding: 8px; display: grid; grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); gap: 6px;">
              <label
                v-for="p in peopleOptions"
                :key="p.enrollment_id"
                style="display: flex; align-items: center; gap: 6px; padding: 5px 8px; border-radius: 7px; border: 1px solid var(--edu-line); font-size: 12px; cursor: pointer;"
              >
                <input
                  type="checkbox"
                  :checked="eventForm.enrollment_ids.includes(p.enrollment_id)"
                  @change="toggleEventAttendee(p.enrollment_id, ($event.target as HTMLInputElement).checked)"
                />
                <span>{{ p.name }}</span>
                <span class="edu-muted" style="font-size: 10.5px;">{{ p.team }}</span>
              </label>
            </div>
          </div>

          <div class="edu-form-footer">
            <button type="button" class="edu-btn" @click="newEventOpen = false">取消</button>
            <button type="submit" class="edu-btn primary" :disabled="eventSaving">
              {{ eventSaving ? '正在创建…' : '创建培训场次' }}
            </button>
          </div>
        </form>
      </EduModal>

      <!-- Event Detail Drawer -->
      <EduModal
        v-model:open="eventDetailOpen"
        :title="selectedEvent ? `培训场次 · ${selectedEvent.title}` : '培训场次详情'"
        eyebrow="FIELD TRAINING"
        drawer
        swipe-to-close
      >
        <div v-if="selectedEvent" style="display: flex; flex-direction: column; gap: 16px;">
          <div style="padding: 14px; border-radius: 11px; border: 1px solid var(--edu-line); background: var(--edu-surface-alt); font-size: 12.5px; line-height: 1.65;">
            <div>
              <span class="edu-badge blue" style="margin-right: 6px;">{{ EDU_LEVELS[selectedEvent.level - 1] }}</span>
              <span v-if="selectedEvent.area_name" class="edu-badge green" style="margin-right: 6px;">{{ selectedEvent.area_name }}</span>
              <strong>讲师：</strong>{{ selectedEvent.trainer }} · <strong>地点：</strong>{{ selectedEvent.location }}
            </div>
            <div class="edu-muted" style="margin-top: 6px;">
              开课：{{ formatEduDate(selectedEvent.starts_at, true) }} · 时长 {{ selectedEvent.minutes }} 分钟
            </div>
            <div style="margin-top: 8px; white-space: pre-wrap;">{{ selectedEvent.content }}</div>
          </div>

          <div style="display: flex; gap: 8px; flex-wrap: wrap;">
            <button
              v-if="selectedEvent.status === 'scheduled' && canEdit"
              type="button"
              class="edu-btn primary sm"
              @click="openCheckinQr(selectedEvent.id, selectedEvent.title)"
            >
              <ExternalLink :size="13" /> 生成现场签到二维码
            </button>
            <button v-if="canEdit" type="button" class="edu-btn sm" :disabled="eventActionBusy" @click="exportEventDocx">
              <Download :size="13" /> 导出签到记录 (.docx)
            </button>
          </div>

          <div>
            <strong style="display: block; font-size: 13px; margin-bottom: 8px;">参训名单与签到 ({{ selectedEvent.attendees.length }} 人)</strong>
            <div v-if="selectedEvent.attendees.length" style="display: flex; flex-direction: column; gap: 8px;">
              <div
                v-for="att in selectedEvent.attendees"
                :key="att.enrollment_id"
                style="display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 10px 12px; border: 1px solid var(--edu-line); border-radius: 9px; font-size: 12.5px;"
              >
                <div>
                  <strong style="margin-right: 8px;">{{ att.name }}</strong>
                  <span class="edu-muted">{{ att.checked_in_at ? `已签到 (${formatEduDate(att.checked_in_at, true)})` : '未签到' }}</span>
                </div>
                <div v-if="canEdit && selectedEvent.status === 'scheduled' && !att.checked_in_at" style="display: flex; gap: 6px;">
                  <button type="button" class="edu-btn primary sm" :disabled="eventActionBusy" @click="checkinAttendee(att)">现场签到</button>
                  <button type="button" class="edu-btn sm" @click="openBackfill(att)">补录</button>
                </div>
                <span v-else-if="att.checked_in_at" :class="['edu-badge', att.completed_at ? 'green' : 'blue']">
                  {{ att.completed_at ? '已计入档案' : '已签到' }}
                </span>
                <span v-else class="edu-badge">未签到</span>
              </div>
            </div>
            <div v-else class="edu-empty" style="padding: 24px;"><p>暂无指定参训人员，工人可通过签到码直接加入</p></div>
          </div>

          <template v-if="selectedEvent.status === 'scheduled' && canEdit">
            <div style="border-top: 1px solid var(--edu-line); padding-top: 14px;">
              <strong style="display: block; font-size: 13px; margin-bottom: 8px;">现场照片存证与办结培训</strong>
              <input ref="proofInputRef" type="file" accept="image/*" multiple style="display: none" @change="onProofSelected" />
              <button type="button" class="edu-btn sm" :disabled="eventActionBusy" @click="proofInputRef?.click()">
                <ArrowUpToLine :size="13" /> 上传现场培训照片
              </button>
              <div v-if="proofIds.length" style="display: flex; gap: 10px; flex-wrap: wrap; margin-top: 10px;">
                <div v-for="(pid, idx) in proofIds" :key="pid" style="display: flex; flex-direction: column; gap: 4px; align-items: center;">
                  <button
                    type="button"
                    style="border: 1px solid var(--edu-line); border-radius: 8px; padding: 0; overflow: hidden; cursor: zoom-in;"
                    @click="lightboxSrc = eduAssetUrl(pid); lightboxTitle = '现场培训存证'; lightboxOpen = true;"
                  >
                    <img :src="eduAssetUrl(pid, { thumbnail: 320 })" alt="现场照片" style="width: 96px; height: 72px; object-fit: cover; display: block;" />
                  </button>
                  <button type="button" class="edu-btn danger-soft sm" @click="proofIds.splice(idx, 1)">
                    <Trash2 :size="12" /> 移除
                  </button>
                </div>
              </div>
              <label style="display: flex; align-items: flex-start; gap: 8px; margin: 12px 0; font-size: 12.5px; cursor: pointer;">
                <input v-model="confirmActualTraining" type="checkbox" style="margin-top: 3px; accent-color: var(--edu-primary);" />
                <span>我确认本次现场集中培训已真实完成并到达规定学时，保存所有已签到人员的教育记录。</span>
              </label>
              <button type="button" class="edu-btn primary block" :disabled="eventActionBusy" @click="completeEvent">
                <Check :size="15" /> 确认完成本场培训并入档
              </button>
            </div>
          </template>

          <template v-else-if="selectedEvent.proof_ids?.length">
            <div>
              <strong style="display: block; font-size: 13px; margin-bottom: 8px;">现场存证照片</strong>
              <div style="display: flex; gap: 10px; flex-wrap: wrap;">
                <button
                  v-for="pid in selectedEvent.proof_ids"
                  :key="pid"
                  type="button"
                  style="border: 1px solid var(--edu-line); border-radius: 8px; padding: 0; overflow: hidden; cursor: zoom-in;"
                  @click="lightboxSrc = eduAssetUrl(pid); lightboxTitle = '现场存证照片'; lightboxOpen = true;"
                >
                  <img :src="eduAssetUrl(pid, { thumbnail: 320 })" alt="存证照片" style="width: 112px; height: 84px; object-fit: cover; display: block;" />
                </button>
              </div>
            </div>
          </template>
        </div>
      </EduModal>

      <!-- Backfill Checkin Modal -->
      <EduModal v-model:open="backfillOpen" title="补录现场实际签到" center-spring swipe-to-close :close-disabled="eventActionBusy">
        <div class="edu-field">
          <div class="edu-field-control label-raised">
            <input v-model="backfillActualAt" type="datetime-local" />
            <label>实际签到时间</label>
          </div>
        </div>
        <div class="edu-field">
          <div class="edu-field-control edu-textarea-control">
            <textarea v-model="backfillNote" rows="3" placeholder="例如：现场手机未带/扫码失败，经带班班长确认实际参训" />
            <label>情况说明（至少 5 字） *</label>
          </div>
        </div>
        <div class="edu-form-footer">
          <button type="button" class="edu-btn" @click="backfillOpen = false">取消</button>
          <button type="button" class="edu-btn primary" :disabled="eventActionBusy" @click="submitBackfill">确认补录</button>
        </div>
      </EduModal>

      <!-- Create / Edit Course Modal -->
      <EduModal v-model:open="courseModalOpen" :title="editingCourseId ? '编辑教育课程' : '新建教育课程'" wide frosted-sheet swipe-to-close :close-disabled="courseSaving">
        <form @submit.prevent="saveCourse">
          <input ref="courseVideoInputRef" type="file" accept="video/mp4" style="display: none" @change="onCourseVideoSelected" />
          <div class="edu-field">
            <div class="edu-field-control">
              <input v-model="courseForm.title" placeholder="输入课程标题" required />
              <label>课程标题 *</label>
            </div>
          </div>
          <div class="edu-form-grid">
            <div class="edu-field">
              <div class="edu-field-control label-raised">
                <select v-model.number="courseForm.level">
                  <option v-for="(lv, idx) in EDU_LEVELS" :key="lv" :value="idx + 1">{{ lv }}</option>
                </select>
                <label>教育级别</label>
              </div>
            </div>
            <div class="edu-field">
              <div class="edu-field-control">
                <input v-model.number="courseForm.minutes" type="number" min="1" max="480" required />
                <label>图文课程学时（分钟）</label>
              </div>
            </div>
          </div>
          <div class="edu-field">
            <div class="edu-field-control edu-textarea-control">
              <textarea v-model="courseForm.content" rows="7" placeholder="请填写完整的文字培训讲义（至少 10 字）" required />
              <label>课程正文 / 视频文字讲义 *</label>
            </div>
          </div>
          <div style="display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; margin-bottom: 12px;">
            <div style="display: flex; gap: 8px; align-items: center;">
              <button type="button" class="edu-btn sm" @click="courseVideoInputRef?.click()">
                <ArrowUpToLine :size="13" /> {{ courseForm.video_id ? '更换课程 MP4' : '上传课程 MP4（可选）' }}
              </button>
              <span v-if="courseForm.video_id" class="edu-badge green">已挂载视频</span>
            </div>
            <label style="display: flex; align-items: center; gap: 6px; font-size: 12.5px; cursor: pointer;">
              <input v-model="courseForm.published" type="checkbox" style="accent-color: var(--edu-primary);" />
              <span>立即发布上线</span>
            </label>
          </div>
          <div v-if="courseVideoProgress" class="edu-upload-meter">
            <div class="edu-progress-bar"><span :style="{ width: `${courseVideoProgress.percent}%` }" /></div>
          </div>
          <div class="edu-form-footer">
            <button type="button" class="edu-btn" @click="courseModalOpen = false">取消</button>
            <button type="submit" class="edu-btn primary" :disabled="courseSaving">{{ courseSaving ? '保存中…' : '保存课程' }}</button>
          </div>
        </form>
      </EduModal>

      <QrCodeModal
        v-model:open="qrOpen"
        :title="qrTitle"
        :subtitle="qrSubtitle"
        :url="qrUrl"
        :expires-at="qrExpires"
        :loading="qrLoading"
        @regenerate="qrEventId && openCheckinQr(qrEventId, '现场培训')"
      />

      <EduImageLightbox v-model:open="lightboxOpen" :src="lightboxSrc" :title="lightboxTitle" />
    </div>
  </div>
</template>
