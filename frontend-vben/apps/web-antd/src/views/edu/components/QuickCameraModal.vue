<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { ArrowUpToLine, Camera, Eye, ImagePlus, LoaderCircle } from '@vben/icons';
import EduModal from './EduModal.vue';

const props = withDefaults(
  defineProps<{
    open: boolean;
    title: string;
    mode: 'avatar' | 'medical';
    currentAssetId?: string | null;
    uploading?: boolean;
  }>(),
  {
    currentAssetId: null,
    uploading: false,
  },
);

const emit = defineEmits<{
  (e: 'update:open', value: boolean): void;
  (e: 'capture', file: File): void;
  (e: 'preview'): void;
}>();

const videoRef = ref<HTMLVideoElement | null>(null);
const albumInputRef = ref<HTMLInputElement | null>(null);
const sysCamInputRef = ref<HTMLInputElement | null>(null);
const docInputRef = ref<HTMLInputElement | null>(null);

const cameraReady = ref(false);
const cameraError = ref('');
const capturing = ref(false);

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
  cameraReady.value = false;
}

async function startCamera() {
  stopStream();
  cameraError.value = '';
  if (!navigator.mediaDevices?.getUserMedia) {
    cameraError.value = '当前浏览器不支持实时取景，可点击拍照调用系统相机或从相册/文档上传';
    return;
  }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({
      video: {
        facingMode: { ideal: 'environment' },
        width: { ideal: 1920 },
        height: { ideal: 1080 },
      },
      audio: false,
    });
    if (!mounted || !props.open) {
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
        if (mounted && props.open) {
          cameraError.value = '相机连接已中断，可点击拍照调用系统相机或从相册/文档上传';
          cameraReady.value = false;
        }
      });
    }
    if (videoRef.value) {
      videoRef.value.srcObject = stream;
      await videoRef.value.play().catch(() => {});
    }
  } catch {
    cameraError.value = '无法开启相机实时预览，可点击拍照调用系统相机或从相册上传';
  }
}

watch(
  () => props.open,
  async (val) => {
    if (val) {
      await nextTick();
      if (props.open) {
        void startCamera();
      }
    } else {
      stopStream();
    }
  },
);

onBeforeUnmount(() => {
  mounted = false;
  stopStream();
});

function captureAndSave() {
  const v = videoRef.value;
  if (!v || !v.videoWidth || !v.videoHeight || capturing.value) return;
  capturing.value = true;
  const scale = Math.min(1, 2400 / Math.max(v.videoWidth, v.videoHeight));
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(v.videoWidth * scale));
  canvas.height = Math.max(1, Math.round(v.videoHeight * scale));
  const ctx = canvas.getContext('2d');
  if (!ctx) {
    capturing.value = false;
    return;
  }
  ctx.drawImage(v, 0, 0, canvas.width, canvas.height);
  canvas.toBlob(
    (blob) => {
      capturing.value = false;
      if (!blob || !mounted) return;
      stopStream();
      const fname = props.mode === 'avatar' ? 'avatar.jpg' : 'medical-report.jpg';
      emit('capture', new File([blob], fname, { type: 'image/jpeg' }));
      emit('update:open', false);
    },
    'image/jpeg',
    0.94,
  );
}

function onFileSelected(ev: Event) {
  const input = ev.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = '';
  if (!file) return;
  stopStream();
  emit('capture', file);
  emit('update:open', false);
}

function previewExisting() {
  stopStream();
  emit('update:open', false);
  emit('preview');
}
</script>

<template>
  <EduModal
    :open="open"
    :title="title"
    modal-class="edu-quick-camera-modal"
    center-spring
    swipe-to-close
    :close-disabled="uploading || capturing"
    @update:open="emit('update:open', $event)"
  >
    <template #head-extra>
      <button v-if="currentAssetId" type="button" class="edu-btn sm" @click="previewExisting">
        <Eye :size="13" /> 查看已传
      </button>
    </template>

    <input ref="albumInputRef" type="file" accept="image/*" style="display: none" @change="onFileSelected" />
    <input ref="sysCamInputRef" type="file" accept="image/*" capture="environment" style="display: none" @change="onFileSelected" />
    <input
      ref="docInputRef"
      type="file"
      accept=".pdf,.doc,.docx,.xls,.xlsx,application/pdf,application/msword,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.ms-excel,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,image/*"
      style="display: none"
      @change="onFileSelected"
    />

    <div class="edu-quick-camera-stage">
      <video ref="videoRef" autoplay playsinline muted @loadedmetadata="cameraReady = true" />
    </div>

    <div v-if="cameraError" class="edu-form-error" style="margin-top: 8px; flex-shrink: 0;">{{ cameraError }}</div>

    <div :class="['edu-quick-camera-footer', { 'has-doc': mode === 'medical' }]">
      <button type="button" class="edu-btn" :disabled="uploading || capturing" @click="albumInputRef?.click()">
        <ImagePlus :size="14" /> 相册
      </button>
      <button
        type="button"
        class="edu-btn primary"
        :disabled="uploading || capturing || (!cameraReady && !cameraError)"
        @click="cameraError ? sysCamInputRef?.click() : captureAndSave()"
      >
        <LoaderCircle v-if="uploading || capturing" :size="14" class="edu-spin" />
        <Camera v-else :size="14" />
        {{ uploading ? '保存中…' : '拍照' }}
      </button>
      <button
        v-if="mode === 'medical'"
        type="button"
        class="edu-btn"
        :disabled="uploading || capturing"
        @click="docInputRef?.click()"
      >
        <ArrowUpToLine :size="14" /> 上传文档
      </button>
    </div>
  </EduModal>
</template>
