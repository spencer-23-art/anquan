<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { Check, Eraser, ShieldCheck } from '@vben/icons';
import { EDU_LEVELS, workerPost, workerUpload, type EduPerson } from '#/api/edu';
import EduModal from './EduModal.vue';

const props = withDefaults(
  defineProps<{
    person: EduPerson;
    level: number;
    inline?: boolean;
    open?: boolean;
  }>(),
  {
    inline: false,
    open: true,
  },
);

const emit = defineEmits<{
  (e: 'close'): void;
  (e: 'saved'): void;
}>();

const canvasRef = ref<HTMLCanvasElement | null>(null);
const consent = ref(false);
const busy = ref(false);
const hasStroke = ref(false);
const errorText = ref('');

let drawing = false;
let strokes = 0;
let initialized = false;
let resizeObserver: ResizeObserver | null = null;

function resizeCanvas() {
  const c = canvasRef.value;
  if (!c) return;
  const rect = c.getBoundingClientRect();
  const ratio = window.devicePixelRatio || 1;
  if (!rect.width || !rect.height) return;
  const targetW = Math.round(rect.width * ratio);
  const targetH = Math.round(rect.height * ratio);
  if (initialized && c.width === targetW && c.height === targetH) return;

  const snapshot = document.createElement('canvas');
  snapshot.width = c.width;
  snapshot.height = c.height;
  snapshot.getContext('2d')?.drawImage(c, 0, 0);

  c.width = targetW;
  c.height = targetH;
  const ctx = c.getContext('2d');
  if (!ctx) return;
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  if (snapshot.width > 0 && snapshot.height > 0) {
    ctx.drawImage(snapshot, 0, 0, rect.width, rect.height);
  }
  ctx.lineWidth = 2.8;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  ctx.strokeStyle = '#0f172a';
  initialized = true;
}

watch(
  () => props.open,
  async (val) => {
    if (val) {
      await nextTick();
      requestAnimationFrame(resizeCanvas);
    }
  },
  { immediate: true },
);

onMounted(() => {
  resizeCanvas();
  if (canvasRef.value?.parentElement && typeof ResizeObserver !== 'undefined') {
    resizeObserver = new ResizeObserver(resizeCanvas);
    resizeObserver.observe(canvasRef.value.parentElement);
  }
  window.addEventListener('resize', resizeCanvas);
});

onBeforeUnmount(() => {
  resizeObserver?.disconnect();
  window.removeEventListener('resize', resizeCanvas);
});

function getPos(e: PointerEvent): [number, number] {
  const rect = (e.currentTarget as HTMLCanvasElement).getBoundingClientRect();
  return [e.clientX - rect.left, e.clientY - rect.top];
}

function onPointerDown(e: PointerEvent) {
  e.preventDefault();
  window.getSelection()?.removeAllRanges();
  const c = canvasRef.value;
  const ctx = c?.getContext('2d');
  if (!c || !ctx) return;
  drawing = true;
  const [x, y] = getPos(e);
  ctx.beginPath();
  ctx.moveTo(x, y);
  c.setPointerCapture(e.pointerId);
}

function onPointerMove(e: PointerEvent) {
  if (!drawing) return;
  e.preventDefault();
  const ctx = canvasRef.value?.getContext('2d');
  if (!ctx) return;
  const [x, y] = getPos(e);
  ctx.lineTo(x, y);
  ctx.stroke();
  strokes++;
  hasStroke.value = true;
}

function onPointerUp() {
  drawing = false;
}

function clearCanvas() {
  const c = canvasRef.value;
  if (!c) return;
  const ctx = c.getContext('2d');
  ctx?.clearRect(0, 0, c.width, c.height);
  strokes = 0;
  hasStroke.value = false;
}

async function submitSignature() {
  if (strokes < 6) {
    errorText.value = '请先在下方签字框内完整签署本人姓名';
    return;
  }
  if (!consent.value) {
    errorText.value = '请阅读并勾选本人确认声明';
    return;
  }
  const c = canvasRef.value;
  if (!c) return;
  busy.value = true;
  errorText.value = '';
  try {
    const blob = await new Promise<Blob>((resolve, reject) =>
      c.toBlob((b) => (b ? resolve(b) : reject(new Error('签字图片生成失败'))), 'image/png'),
    );
    const asset = await workerUpload(blob, 'signature', props.person.id, 'signature.png');
    await workerPost('/signatures', {
      enrollment_id: props.person.enrollment_id,
      level: props.level,
      asset_id: asset.id,
      consent: true,
    });
    emit('saved');
  } catch (err: any) {
    errorText.value = err?.message || '保存签字失败';
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <div v-if="inline" class="edu-scope">
    <div class="edu-signature-summary">
      <ShieldCheck :size="20" />
      <div>
        <strong style="display: block; font-size: 14px; color: var(--edu-ink);">
          {{ person.name }} · {{ EDU_LEVELS[level - 1] }}
        </strong>
        <p style="margin: 2px 0 0; font-size: 12px; color: var(--edu-ink-soft);">
          请由本人阅读考核结果后，亲自在下方框内正楷签署姓名
        </p>
      </div>
    </div>

    <div class="edu-signature-canvas" @contextmenu.prevent>
      <canvas
        ref="canvasRef"
        aria-label="手写签字区域"
        @pointerdown="onPointerDown"
        @pointermove="onPointerMove"
        @pointerup="onPointerUp"
        @pointercancel="onPointerUp"
      />
      <span v-if="!hasStroke" class="edu-signature-hint">请在此空白区域手写本人姓名</span>
    </div>

    <div style="display: flex; align-items: center; justify-content: space-between; margin-top: 10px;">
      <button type="button" class="edu-btn sm" @click="clearCanvas">
        <Eraser :size="13" /> 清除重写
      </button>
    </div>

    <label style="display: flex; align-items: flex-start; gap: 8px; margin-top: 12px; font-size: 12.5px; line-height: 1.55; cursor: pointer;">
      <input v-model="consent" type="checkbox" style="margin-top: 3px; accent-color: var(--edu-primary);" />
      <span>我已实际参加本级安全培训，核对了教育与考试记录，确认以上信息真实，并由本人亲自签署。</span>
    </label>

    <div v-if="errorText" class="edu-form-error" style="margin-top: 10px;">{{ errorText }}</div>

    <div class="edu-form-footer">
      <button type="button" class="edu-btn primary block" :disabled="busy" @click="submitSignature">
        <Check :size="15" /> {{ busy ? '正在提交签名…' : '确认签字并保存' }}
      </button>
    </div>
  </div>

  <EduModal
    v-else
    :open="open"
    title="本人培训确认与签字"
    eyebrow="WORKER SIGNATURE"
    center-spring
    swipe-to-close
    @close="emit('close')"
  >
    <div class="edu-signature-summary">
      <ShieldCheck :size="20" />
      <div>
        <strong style="display: block; font-size: 14px; color: var(--edu-ink);">
          {{ person.name }} · {{ EDU_LEVELS[level - 1] }}
        </strong>
        <p style="margin: 2px 0 0; font-size: 12px; color: var(--edu-ink-soft);">
          请由本人亲自签署确认参加本级培训
        </p>
      </div>
    </div>

    <div class="edu-signature-canvas" @contextmenu.prevent>
      <canvas
        ref="canvasRef"
        aria-label="手写签字区域"
        @pointerdown="onPointerDown"
        @pointermove="onPointerMove"
        @pointerup="onPointerUp"
        @pointercancel="onPointerUp"
      />
      <span v-if="!hasStroke" class="edu-signature-hint">请在此空白区域手写本人姓名</span>
    </div>

    <div style="display: flex; align-items: center; justify-content: space-between; margin-top: 10px;">
      <button type="button" class="edu-btn sm" @click="clearCanvas">
        <Eraser :size="13" /> 清除重写
      </button>
    </div>

    <label style="display: flex; align-items: flex-start; gap: 8px; margin-top: 12px; font-size: 12.5px; line-height: 1.55; cursor: pointer;">
      <input v-model="consent" type="checkbox" style="margin-top: 3px; accent-color: var(--edu-primary);" />
      <span>我已实际参加本级安全培训，核对了教育与考试记录，确认以上信息真实，并由本人亲自签署。</span>
    </label>

    <div v-if="errorText" class="edu-form-error" style="margin-top: 10px;">{{ errorText }}</div>

    <div class="edu-form-footer">
      <button type="button" class="edu-btn" @click="emit('close')">取消</button>
      <button type="button" class="edu-btn primary" :disabled="busy" @click="submitSignature">
        <Check :size="15" /> {{ busy ? '正在保存…' : '确认签字并保存' }}
      </button>
    </div>
  </EduModal>
</template>
