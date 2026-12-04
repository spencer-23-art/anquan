<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { message } from 'ant-design-vue';
import { Camera, ImagePlus, LoaderCircle, RotateCw, ShieldCheck } from '@vben/icons';
import { eduAssetUrl, eduGet, eduPost, type EduOcrResult } from '#/api/edu';
import EduImageLightbox from './EduImageLightbox.vue';

const props = withDefaults(
  defineProps<{
    currentAssetId?: string | null;
    active?: boolean;
    autoOpen?: boolean;
  }>(),
  {
    currentAssetId: null,
    active: true,
    autoOpen: false,
  },
);

const emit = defineEmits<{
  (e: 'result', payload: EduOcrResult): void;
  (e: 'error', msg: string): void;
}>();

const fileInputRef = ref<HTMLInputElement | null>(null);
const cameraInputRef = ref<HTMLInputElement | null>(null);
const videoRef = ref<HTMLVideoElement | null>(null);
const stageRef = ref<HTMLDivElement | null>(null);

const cameraActive = ref(false);
const cameraReady = ref(false);
const cameraError = ref('');
const shutterFlash = ref(false);
const busy = ref(false);
const statusText = ref('对准身份证人像面，点击下方「拍照识别」立即拍摄');

const localFile = ref<File | null>(null);
const previewAssetId = ref<string | null>(props.currentAssetId || null);
const lightboxOpen = ref(false);

let activeStream: MediaStream | null = null;
let mounted = true;

function stopStream() {
  if (activeStream) {
    activeStream.getTracks().forEach((t) => t.stop());
    activeStream = null;
  }
  if (videoRef.value) {
    videoRef.value.srcObject = null;
  }
  cameraActive.value = false;
  cameraReady.value = false;
}

onBeforeUnmount(() => {
  mounted = false;
  stopStream();
});

async function startCamera(opts: { auto?: boolean } = {}) {
  cameraError.value = '';
  if (!navigator.mediaDevices?.getUserMedia) {
    cameraError.value = '当前环境不支持实时取景，将调用系统相机拍照';
    if (!opts.auto) {
      cameraInputRef.value?.click();
    }
    return;
  }
  stopStream();
  cameraActive.value = true;
  statusText.value = '对准身份证人像面，点击下方「拍照识别」立即拍摄';
  try {
    const stream = await navigator.mediaDevices.getUserMedia({
      video: {
        facingMode: { ideal: 'environment' },
        width: { ideal: 1920 },
        height: { ideal: 1080 },
      },
      audio: false,
    });
    if (!mounted || !cameraActive.value) {
      stream.getTracks().forEach((t) => t.stop());
      return;
    }
    activeStream = stream;
    const track = stream.getVideoTracks()[0];
    if (track) {
      const caps = (track.getCapabilities?.() ?? {}) as MediaTrackCapabilities & { torch?: boolean };
      if (caps.torch) {
        await track.applyConstraints({ advanced: [{ torch: false } as MediaTrackConstraintSet] }).catch(() => {});
      }
      track.addEventListener('ended', () => {
        if (mounted && cameraActive.value) {
          cameraError.value = '相机连接已中断，可重试或从相册上传照片';
          cameraReady.value = false;
        }
      });
    }
    if (videoRef.value) {
      videoRef.value.srcObject = stream;
      await videoRef.value.play().catch(() => {});
    }
  } catch {
    cameraError.value = '无法开启相机实时预览，请检查权限或点击上传照片';
    cameraActive.value = false;
  }
}

watch(
  () => props.currentAssetId,
  (val) => {
    previewAssetId.value = val || null;
    if (!val) {
      localFile.value = null;
    }
  },
);

watch(
  [() => props.active, () => props.autoOpen],
  async ([isActive, shouldAuto]) => {
    if (!isActive) {
      stopStream();
      return;
    }
    if (shouldAuto && !props.currentAssetId && !cameraActive.value) {
      await nextTick();
      if (!mounted || !props.active || !props.autoOpen || props.currentAssetId || cameraActive.value) return;
      void startCamera({ auto: true });
    }
  },
  { immediate: true },
);

defineExpose({
  startCamera,
  stopStream,
});

function onShutterClick() {
  if (cameraActive.value) {
    if (cameraReady.value) {
      captureInline();
    }
    return;
  }
  void startCamera();
}

function captureInline() {
  const v = videoRef.value;
  if (!v || !v.videoWidth || !v.videoHeight) return;
  const stageRect = stageRef.value?.getBoundingClientRect();
  const stageRatio =
    stageRect && stageRect.width > 0 && stageRect.height > 0
      ? stageRect.width / stageRect.height
      : 85.6 / 54;
  const vw = v.videoWidth;
  const vh = v.videoHeight;
  const videoRatio = vw / vh;

  let sx = 0;
  let sy = 0;
  let sw = vw;
  let sh = vh;
  if (videoRatio > stageRatio) {
    sw = vh * stageRatio;
    sx = (vw - sw) / 2;
  } else {
    sh = vw / stageRatio;
    sy = (vh - sh) / 2;
  }
  if (sw <= 0 || sh <= 0) return;

  const canvas = document.createElement('canvas');
  canvas.width = 1080;
  canvas.height = Math.round((1080 * 54) / 85.6);
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  ctx.drawImage(v, sx, sy, sw, sh, 0, 0, canvas.width, canvas.height);

  shutterFlash.value = true;
  setTimeout(() => {
    if (mounted) shutterFlash.value = false;
  }, 180);

  canvas.toBlob(
    (blob) => {
      if (!blob || !mounted) return;
      stopStream();
      const file = new File([blob], 'idcard.jpg', { type: 'image/jpeg' });
      localFile.value = file;
      void runOcr(file, true);
    },
    'image/jpeg',
    0.9,
  );
}

async function onFileSelected(ev: Event) {
  const input = ev.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = '';
  if (!file) return;
  stopStream();
  localFile.value = file;
  await runOcr(file, false);
}

async function runOcr(blob: Blob, framed: boolean) {
  busy.value = true;
  statusText.value = '正在提交身份证照片…';
  try {
    const fd = new FormData();
    fd.append('file', blob, 'idcard.jpg');
    fd.append('framed', String(framed));
    fd.append('kind', 'idcard');
    const job = await eduPost<{ id: string }>('/ocr', fd);
    statusText.value = '正在识别姓名、证件号与住址…';
    for (let i = 0; i < 180 && mounted; i++) {
      await new Promise((r) => setTimeout(r, i < 12 ? 250 : 450));
      const res = await eduGet<{ status: string; result?: EduOcrResult; error?: string }>(`/jobs/${job.id}`);
      if (res.status === 'complete' && res.result) {
        if (res.result.asset_id) previewAssetId.value = res.result.asset_id;
        statusText.value = res.result.id_valid ? '识别完成，已自动填充字段' : '识别完成，请核对身份证号';
        emit('result', res.result);
        return;
      }
      if (res.status === 'failed') {
        throw new Error(res.error || '识别未完成');
      }
    }
    throw new Error('识别超时，请对准取景框重拍或手动输入');
  } catch (err: any) {
    const msg = err?.message || '识别失败';
    statusText.value = '识别未完成，请对准取景框重拍或直接填写';
    emit('error', msg);
  } finally {
    if (mounted) busy.value = false;
  }
}

async function rotatePhoto() {
  const srcBlob = localFile.value;
  if (!srcBlob && !previewAssetId.value) {
    message.info('请先拍照或上传身份证照片');
    return;
  }
  busy.value = true;
  statusText.value = '正在旋转 90° 并重新识别…';
  try {
    let targetBlob: Blob;
    if (srcBlob) {
      targetBlob = srcBlob;
    } else {
      const resp = await fetch(eduAssetUrl(previewAssetId.value!));
      if (!resp.ok) throw new Error('无法加载当前照片');
      targetBlob = await resp.blob();
    }
    const imgUrl = URL.createObjectURL(targetBlob);
    try {
      const img = new Image();
      img.src = imgUrl;
      await img.decode();
      const canvas = document.createElement('canvas');
      canvas.width = img.naturalHeight;
      canvas.height = img.naturalWidth;
      const ctx = canvas.getContext('2d')!;
      ctx.translate(canvas.width / 2, canvas.height / 2);
      ctx.rotate(Math.PI / 2);
      ctx.drawImage(img, -img.naturalWidth / 2, -img.naturalHeight / 2);
      const rotated = await new Promise<Blob | null>((r) => canvas.toBlob(r, 'image/jpeg', 0.9));
      if (!rotated) throw new Error('旋转处理失败');
      const file = new File([rotated], 'rotated-idcard.jpg', { type: 'image/jpeg' });
      localFile.value = file;
      await runOcr(file, false);
    } finally {
      URL.revokeObjectURL(imgUrl);
    }
  } catch (err: any) {
    emit('error', err?.message || '旋转失败');
    busy.value = false;
  }
}
</script>

<template>
  <div class="edu-id-scanner">
    <input ref="cameraInputRef" type="file" accept="image/*" capture="environment" style="display: none" @change="onFileSelected" />
    <input ref="fileInputRef" type="file" accept="image/*" style="display: none" @change="onFileSelected" />

    <div v-if="cameraActive" ref="stageRef" class="edu-camera-stage edu-id-camera-stage">
      <video ref="videoRef" autoplay playsinline muted @loadedmetadata="cameraReady = true" />
      <div
        v-if="shutterFlash"
        style="position: absolute; inset: 0; background: rgb(255 255 255 / 78%); pointer-events: none;"
      />
    </div>

    <div v-else class="edu-scanner-image">
      <button
        v-if="previewAssetId || currentAssetId"
        type="button"
        style="border: 0; background: transparent; padding: 0; width: 100%; height: 100%; cursor: zoom-in;"
        @click="lightboxOpen = true"
      >
        <img
          :src="eduAssetUrl((previewAssetId || currentAssetId)!, { thumbnail: 320 })"
          alt="身份证照片预览"
          style="width: 100%; height: 100%; object-fit: contain;"
        />
      </button>
      <template v-else>
        <div class="edu-id-silhouette">
          <span />
          <div style="flex: 1; display: flex; flex-direction: column; gap: 5px;">
            <i style="display: block; height: 4px; width: 70%; background: var(--edu-soft-primary-border); border-radius: 2px;" />
            <i style="display: block; height: 4px; width: 92%; background: var(--edu-soft-primary-border); border-radius: 2px;" />
          </div>
        </div>
        <span style="font-size: 12px; font-weight: 500; color: var(--edu-ink);">身份证人像面拍照识别</span>
        <small style="font-size: 10.5px; color: var(--edu-ink-soft); margin-top: 2px;">取景框内图像直接快速识别姓名、证件号与住址</small>
      </template>

      <div
        v-if="busy"
        style="position: absolute; inset: 0; background: color-mix(in srgb, var(--edu-surface) 84%, transparent); backdrop-filter: blur(4px); display: flex; align-items: center; justify-content: center; gap: 8px; font-size: 12px; font-weight: 500; color: var(--edu-primary);"
      >
        <LoaderCircle :size="16" class="edu-spin" />
        <span>{{ statusText }}</span>
      </div>
    </div>

    <p v-if="cameraError" class="edu-field-error" style="margin-top: 8px;">{{ cameraError }}</p>
    <p v-else class="edu-muted" style="margin: 8px 0 0; font-size: 11px;">
      <ShieldCheck :size="12" style="vertical-align: -2px; margin-right: 4px;" />
      {{ statusText }}
    </p>

    <div class="edu-scanner-tools">
      <button type="button" class="edu-btn primary sm" :disabled="busy || (cameraActive && !cameraReady)" @click="onShutterClick">
        <Camera :size="14" /> 拍照识别
      </button>
      <button type="button" class="edu-btn sm" :disabled="busy" @click="fileInputRef?.click()">
        <ImagePlus :size="14" /> 上传照片
      </button>
      <button v-if="localFile || previewAssetId || currentAssetId" type="button" class="edu-btn sm" :disabled="busy" @click="rotatePhoto">
        <RotateCw :size="13" /> 旋转
      </button>
    </div>

    <EduImageLightbox
      v-model:open="lightboxOpen"
      :src="(previewAssetId || currentAssetId) ? eduAssetUrl((previewAssetId || currentAssetId)!) : ''"
      title="身份证件图像预览"
    />
  </div>
</template>
