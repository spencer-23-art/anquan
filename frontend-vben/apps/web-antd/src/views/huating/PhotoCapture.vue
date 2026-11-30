<script lang="ts" setup>
import { nextTick, onBeforeUnmount, ref } from 'vue';
import { Button, Modal, message } from 'ant-design-vue';
import { Camera } from '@vben/icons';
import { captureFrame, compressPhoto } from './fieldMedia';

defineProps<{ label: string; loading?: boolean }>();
const emit = defineEmits<{ photo: [file: File] }>();
const camera = ref(false);
const preparing = ref(false);
const video = ref<HTMLVideoElement>();
const fileInput = ref<HTMLInputElement>();
let stream: MediaStream | undefined;
let disposed = false;

function close() {
  camera.value = false;
  stream?.getTracks().forEach((track) => track.stop());
  stream = undefined;
}
onBeforeUnmount(() => { disposed = true; close(); });
async function open() {
  if (!navigator.mediaDevices?.getUserMedia) {
    fileInput.value?.click();
    return;
  }
  preparing.value = true;
  try {
    const source = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: 'environment' } }, audio: false });
    if (disposed) { source.getTracks().forEach((track) => track.stop()); return; }
    stream = source;
    camera.value = true;
    await nextTick();
    if (video.value) video.value.srcObject = stream;
  } catch {
    if (!disposed) fileInput.value?.click();
  } finally { preparing.value = false; }
}
async function accept(file: File) {
  try { emit('photo', await compressPhoto(file)); } catch (error) {
    message.error(error instanceof Error ? error.message : '照片读取失败');
  }
}
function onFile(event: Event) {
  const input = event.target as HTMLInputElement;
  if (input.files?.[0]) void accept(input.files[0]);
  input.value = '';
}
async function capture() {
  if (!video.value || preparing.value) return;
  preparing.value = true;
  try {
    const file = await captureFrame(video.value);
    await accept(file);
    close();
  } catch { message.warning('相机画面尚未准备好，请稍后重试'); }
  finally { preparing.value = false; }
}
</script>

<template>
  <Button :loading="loading || preparing" @click="open"><Camera :size="15" aria-hidden="true" /> {{ label }}</Button>
  <input ref="fileInput" class="hidden" type="file" accept="image/*" capture="environment" @change="onFile" />
  <Modal :open="camera" title="现场拍照" :footer="null" @cancel="close">
    <video ref="video" class="max-h-[55dvh] w-full rounded bg-black object-contain" autoplay muted playsinline></video>
    <Button class="mt-3" type="primary" :loading="preparing" @click="capture">拍照并上传</Button>
  </Modal>
</template>
