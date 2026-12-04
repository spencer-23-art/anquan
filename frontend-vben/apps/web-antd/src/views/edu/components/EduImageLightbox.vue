<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { ChevronLeft, ChevronRight, X } from '@vben/icons';

export interface LightboxItem {
  caption?: string;
  src: string;
}

const props = withDefaults(
  defineProps<{
    index?: number;
    items?: LightboxItem[];
    open: boolean;
    src?: string;
    title?: string;
  }>(),
  {
    index: 0,
    items: () => [],
    src: '',
    title: '',
  },
);

const emit = defineEmits<{
  close: [];
  'update:index': [idx: number];
  'update:open': [val: boolean];
}>();

const dialogRef = ref<HTMLDialogElement | null>(null);
const imageReady = ref(false);
const activeIdx = ref(0);

const normalizedItems = computed<LightboxItem[]>(() => {
  if (props.items && props.items.length > 0) return props.items;
  if (props.src) return [{ src: props.src, caption: props.title }];
  return [];
});

const currentItem = computed(() => normalizedItems.value[activeIdx.value] || null);

watch(
  () => props.index,
  (idx) => {
    activeIdx.value = idx;
    imageReady.value = false;
  },
  { immediate: true },
);

watch(
  () => props.open,
  async (val) => {
    await nextTick();
    const el = dialogRef.value;
    if (!el) return;
    if (val) {
      imageReady.value = false;
      activeIdx.value = Math.max(0, Math.min(props.index || 0, Math.max(0, normalizedItems.value.length - 1)));
      if (!el.open) el.showModal();
    } else if (el.open) {
      el.close();
    }
  },
  { immediate: true },
);

function close() {
  if (dialogRef.value?.open) dialogRef.value.close();
  emit('update:open', false);
  emit('close');
}

function step(delta: number) {
  if (normalizedItems.value.length <= 1) return;
  const next = (activeIdx.value + delta + normalizedItems.value.length) % normalizedItems.value.length;
  activeIdx.value = next;
  imageReady.value = false;
  emit('update:index', next);
}

onBeforeUnmount(() => {
  if (dialogRef.value?.open) dialogRef.value.close();
});
</script>

<template>
  <dialog
    ref="dialogRef"
    class="edu-lightbox"
    aria-label="图片大图预览"
    @cancel.prevent="close"
    @click="$event.target === dialogRef && close()"
  >
    <button type="button" class="edu-lightbox-close" aria-label="关闭大图" @click="close">
      <X :size="20" />
    </button>

    <button
      v-if="normalizedItems.length > 1"
      type="button"
      class="edu-lightbox-nav prev"
      aria-label="上一张"
      @click.stop="step(-1)"
    >
      <ChevronLeft :size="20" />
    </button>

    <img
      v-if="currentItem"
      :key="currentItem.src"
      :src="currentItem.src"
      :alt="currentItem.caption || '预览图片'"
      :class="['edu-lightbox-img', { ready: imageReady }]"
      @load="imageReady = true"
      @error="imageReady = true"
      @click.stop
    />

    <button
      v-if="normalizedItems.length > 1"
      type="button"
      class="edu-lightbox-nav next"
      aria-label="下一张"
      @click.stop="step(1)"
    >
      <ChevronRight :size="20" />
    </button>

    <div v-if="currentItem?.caption || normalizedItems.length > 1" class="edu-lightbox-caption">
      {{ currentItem?.caption || '' }}
      <span v-if="normalizedItems.length > 1" style="margin-left: 8px; opacity: 0.72;">
        {{ activeIdx + 1 }} / {{ normalizedItems.length }}
      </span>
    </div>
  </dialog>
</template>
