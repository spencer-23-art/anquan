<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue';
import { Camera, ImagePlus, LoaderCircle, Trash2 } from '@vben/icons';
import { eduAssetUrl, eduGet, eduPost, eduUploadWithProgress, type EduCertOcrResult } from '#/api/edu';
import EduImageLightbox from './EduImageLightbox.vue';
import EduModal from './EduModal.vue';
import EduSlidingTabs from './EduSlidingTabs.vue';

export interface CertificateDraft {
  name: string;
  number: string;
  expires_on: string;
  asset_id: string | null;
}

const props = withDefaults(
  defineProps<{
    modelValue: CertificateDraft;
    personId?: number;
  }>(),
  {
    personId: undefined,
  },
);

const emit = defineEmits<{
  (e: 'update:modelValue', value: CertificateDraft): void;
  (e: 'remove'): void;
}>();

const GUIDE_KEY = 'zhuan.documentGuide';
const guide = ref<'landscape' | 'portrait'>((() => {
  try {
    return localStorage.getItem(GUIDE_KEY) === 'portrait' ? 'portrait' : 'landscape';
  } catch {
    return 'landscape';
  }
})());

const fileInputRef = ref<HTMLInputElement | null>(null);
const cameraModalOpen = ref(false);
const videoRef = ref<HTMLVideoElement | null>(null);
const cameraReady = ref(false);
const cameraError = ref('');
const busy = ref(false);
const errorText = ref('');
const ocrText = ref('');
const isPdf = ref(false);
const localPreviewUrl = ref('');
const lightboxOpen = ref(false);

let activeStream: MediaStream | null = null;
let mounted = true;

function updateField<K extends keyof CertificateDraft>(key: K, val: CertificateDraft[K]) {
  emit('update:modelValue', { ...props.modelValue, [key]: val });
}

function setGuide(mode: string) {
  const next = mode === 'portrait' ? 'portrait' : 'landscape';
  guide.value = next;
  try {
    localStorage.setItem(GUIDE_KEY, next);
  } catch {
    // ignore storage errors
  }
}

const previewSrc = computed(() => {
  if (localPreviewUrl.value && !isPdf.value) return localPreviewUrl.value;
  if (!isPdf.value && props.modelValue.asset_id) {
    return eduAssetUrl(props.modelValue.asset_id, { thumbnail: 960 });
  }
  return '';
});

function stopCamera() {
  if (activeStream) {
    activeStream.getTracks().forEach((t) => t.stop());
    activeStream = null;
  }
  if (videoRef.value) videoRef.value.srcObject = null;
  cameraReady.value = false;
  cameraModalOpen.value = false;
}

onBeforeUnmount(() => {
  mounted = false;
  stopCamera();
  if (localPreviewUrl.value) URL.revokeObjectURL(localPreviewUrl.value);
});

async function openCamera() {
  cameraError.value = '';
  if (!navigator.mediaDevices?.getUserMedia) {
    fileInputRef.value?.click();
    return;
  }
  cameraModalOpen.value = true;
  try {
    const stream = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: { ideal: 'environment' }, width: { ideal: 1920 }, height: { ideal: 1080 } },
      audio: false,
    });
    if (!mounted || !cameraModalOpen.value) {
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
    }
    if (videoRef.value) {
      videoRef.value.srcObject = stream;
      await videoRef.value.play().catch(() => {});
    }
  } catch {
    cameraError.value = '无法开启实时相机，请点击下方上传证件照片或 PDF';
  }
}

function captureCamera() {
  const v = videoRef.value;
  if (!v || !v.videoWidth || !v.videoHeight) return;
  const scale = Math.min(1, 2400 / Math.max(v.videoWidth, v.videoHeight));
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(v.videoWidth * scale));
  canvas.height = Math.max(1, Math.round(v.videoHeight * scale));
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  ctx.drawImage(v, 0, 0, canvas.width, canvas.height);
  canvas.toBlob(
    (blob) => {
      if (!blob) return;
      stopCamera();
      void handleFile(new File([blob], 'certificate.jpg', { type: 'image/jpeg' }));
    },
    'image/jpeg',
    0.94,
  );
}

async function onFileSelected(ev: Event) {
  const input = ev.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = '';
  if (!file) return;
  stopCamera();
  await handleFile(file);
}

async function handleFile(file: File) {
  errorText.value = '';
  busy.value = true;
  try {
    const pdf = file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf');
    isPdf.value = pdf;
    if (localPreviewUrl.value) URL.revokeObjectURL(localPreviewUrl.value);
    localPreviewUrl.value = pdf ? '' : URL.createObjectURL(file);

    if (pdf) {
      const uploaded = await eduUploadWithProgress(file, 'certificate', undefined, props.personId);
      emit('update:modelValue', { ...props.modelValue, asset_id: uploaded.id });
      return;
    }

    const fd = new FormData();
    fd.append('file', file, file.name || 'certificate.jpg');
    fd.append('framed', 'true');
    fd.append('kind', 'certificate');
    const job = await eduPost<{ id: string }>('/ocr', fd);
    for (let i = 0; i < 180 && mounted; i++) {
      await new Promise((r) => setTimeout(r, 700));
      const res = await eduGet<{ status: string; result?: EduCertOcrResult; error?: string }>(`/jobs/${job.id}`);
      if (res.status === 'complete' && res.result) {
        ocrText.value = res.result.text || '';
        emit('update:modelValue', {
          name: res.result.name || props.modelValue.name,
          number: res.result.number || props.modelValue.number,
          expires_on: res.result.expires_on || props.modelValue.expires_on,
          asset_id: res.result.asset_id || props.modelValue.asset_id,
        });
        return;
      }
      if (res.status === 'failed') {
        throw new Error(res.error || '识别未完成，请直接核对或上传附件');
      }
    }
    throw new Error('识别超时，可保留图片后手动填写字段');
  } catch (err: any) {
    errorText.value = err?.message || '证件识别/上传失败';
  } finally {
    if (mounted) busy.value = false;
  }
}
</script>

<template>
  <div class="edu-certificate-draft">
    <input ref="fileInputRef" type="file" accept="image/*,application/pdf" style="display: none" @change="onFileSelected" />

    <div style="display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; margin-bottom: 10px;">
      <strong style="font-size: 12.5px; color: var(--edu-ink);">特种作业 / 资质证书</strong>
      <div style="display: flex; gap: 6px; flex-wrap: wrap;">
        <button type="button" class="edu-btn sm" :disabled="busy" @click="openCamera">
          <Camera :size="13" /> 拍照识别
        </button>
        <button type="button" class="edu-btn sm" :disabled="busy" @click="fileInputRef?.click()">
          <ImagePlus :size="13" /> 上传图/PDF
        </button>
        <button type="button" class="edu-btn danger-soft sm" aria-label="移除资质证书" @click="emit('remove')">
          <Trash2 :size="13" />
        </button>
      </div>
    </div>

    <div v-if="busy" style="display: flex; align-items: center; gap: 8px; font-size: 12px; color: var(--edu-primary); margin-bottom: 8px;">
      <LoaderCircle :size="14" class="edu-spin" />
      <span>正在上传并识别证书信息…</span>
    </div>

    <div v-if="errorText" class="edu-form-error">{{ errorText }}</div>

    <div v-if="previewSrc || (isPdf && modelValue.asset_id)" style="margin-bottom: 10px;">
      <button
        v-if="previewSrc"
        type="button"
        style="border: 1px solid var(--edu-line); border-radius: 8px; background: var(--edu-surface-alt); padding: 4px; width: 100%; cursor: zoom-in; display: flex; justify-content: center;"
        @click="lightboxOpen = true"
      >
        <img :src="previewSrc" alt="证件附件" style="max-height: 112px; border-radius: 6px; object-fit: contain;" />
      </button>
      <span v-else class="edu-badge blue">已上传 PDF 证件附件</span>
    </div>

    <div class="edu-form-grid" style="grid-template-columns: 1fr;">
      <div class="edu-field">
        <div class="edu-field-control">
          <input
            :value="modelValue.name"
            placeholder="例如：焊工证 / 电工证"
            @input="updateField('name', ($event.target as HTMLInputElement).value)"
          />
          <label>证件名称 *</label>
        </div>
      </div>
      <div class="edu-field">
        <div class="edu-field-control">
          <input
            :value="modelValue.number"
            placeholder="证书编号或 T+身份证号"
            @input="updateField('number', ($event.target as HTMLInputElement).value)"
          />
          <label>证件编号</label>
        </div>
      </div>
      <div class="edu-field" style="margin-bottom: 0;">
        <div class="edu-field-control label-raised">
          <input
            type="date"
            :value="modelValue.expires_on"
            placeholder="YYYY-MM-DD"
            @input="updateField('expires_on', ($event.target as HTMLInputElement).value)"
          />
          <label>有效期至</label>
        </div>
      </div>
    </div>

    <details v-if="ocrText" style="margin-top: 10px;">
      <summary>查看 OCR 原文摘录（供核对）</summary>
      <pre style="margin: 8px 0 0; padding: 8px 10px; border-radius: 8px; background: var(--edu-surface-alt); font-size: 11px; white-space: pre-wrap; color: var(--edu-ink-soft);">{{ ocrText }}</pre>
    </details>

    <EduImageLightbox
      v-model:open="lightboxOpen"
      :src="modelValue.asset_id ? eduAssetUrl(modelValue.asset_id) : previewSrc"
      :title="modelValue.name || '资质证书预览'"
    />

    <EduModal v-model:open="cameraModalOpen" title="拍摄资质证件" center-spring swipe-to-close @close="stopCamera">
      <div style="display: flex; justify-content: center; margin-bottom: 12px;">
        <EduSlidingTabs
          :value="guide"
          :items="[{ key: 'landscape', label: '横向卡片' }, { key: 'portrait', label: '竖向文件' }]"
          @change="setGuide"
        />
      </div>
      <div
        class="edu-camera-stage"
        :style="{ aspectRatio: guide === 'landscape' ? '1.5/1' : '0.72/1', height: 'auto', maxHeight: '56dvh' }"
      >
        <video ref="videoRef" autoplay playsinline muted @loadedmetadata="cameraReady = true" />
        <div :class="['edu-camera-frame', { square: guide === 'portrait' }]">
          <span /><span /><span /><span />
        </div>
      </div>
      <div v-if="cameraError" class="edu-form-error" style="margin-top: 10px;">{{ cameraError }}</div>
      <div class="edu-form-footer">
        <button type="button" class="edu-btn" @click="fileInputRef?.click()">相册 / PDF</button>
        <button type="button" class="edu-btn primary" :disabled="!cameraReady || !!cameraError" @click="captureCamera">
          <Camera :size="14" /> 拍照并识别
        </button>
      </div>
    </EduModal>
  </div>
</template>
