<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { X } from '@vben/icons';
import '../edu-system.css';

const props = withDefaults(
  defineProps<{
    centerSpring?: boolean;
    closeDisabled?: boolean;
    drawer?: boolean;
    eyebrow?: string;
    frostedSheet?: boolean;
    modalClass?: string;
    open: boolean;
    swipeToClose?: boolean;
    title: string;
    wide?: boolean;
  }>(),
  {
    centerSpring: false,
    closeDisabled: false,
    drawer: false,
    eyebrow: '',
    frostedSheet: false,
    modalClass: '',
    swipeToClose: false,
    wide: false,
  },
);

const emit = defineEmits<{
  close: [];
  'update:open': [value: boolean];
}>();

const dialogRef = ref<HTMLDialogElement | null>(null);
const bodyRef = ref<HTMLDivElement | null>(null);
const closing = ref(false);
const dragState = ref<'idle' | 'dragging' | 'settling' | 'dismiss'>('idle');
const dragY = ref(0);
const dismissMs = ref(220);

let startY = 0;
let startTime = 0;
let trackingTouch = false;
let dragCommitted = false;
let closeTimer: number | null = null;

const isMobileViewport = () => typeof window !== 'undefined' && window.innerWidth <= 767;

function syncOpenState(show: boolean) {
  const el = dialogRef.value;
  if (!el) return;
  if (closeTimer) {
    window.clearTimeout(closeTimer);
    closeTimer = null;
  }
  closing.value = false;
  dragState.value = 'idle';
  dragY.value = 0;

  if (show) {
    if (!el.open) {
      el.showModal();
    }
  } else if (el.open) {
    el.close();
  }
}

watch(
  () => props.open,
  async (val) => {
    await nextTick();
    syncOpenState(val);
  },
  { immediate: true },
);

function requestClose() {
  if (props.closeDisabled || closing.value) return;
  const el = dialogRef.value;
  if (!el || !el.open) {
    emit('update:open', false);
    emit('close');
    return;
  }
  closing.value = true;
  closeTimer = window.setTimeout(() => {
    closing.value = false;
    if (el.open) el.close();
    emit('update:open', false);
    emit('close');
  }, 190);
}

function handleCancel(e: Event) {
  e.preventDefault();
  requestClose();
}

function handleBackdropClick(e: MouseEvent) {
  if (e.target === dialogRef.value) {
    requestClose();
  }
}

function handleTouchStart(e: TouchEvent) {
  if (!props.swipeToClose || props.closeDisabled || !isMobileViewport() || e.touches.length !== 1) return;
  const body = bodyRef.value;
  if (body && body.scrollTop > 2) return;
  trackingTouch = true;
  dragCommitted = false;
  startY = e.touches[0]?.clientY ?? 0;
  startTime = performance.now();
}

function handleTouchMove(e: TouchEvent) {
  if (!trackingTouch || e.touches.length !== 1) return;
  const dy = (e.touches[0]?.clientY ?? 0) - startY;
  if (!dragCommitted) {
    if (dy <= 6) {
      if (dy < -8) trackingTouch = false;
      return;
    }
    dragCommitted = true;
    dragState.value = 'dragging';
  }
  e.preventDefault();
  const resisted = dy <= 96 ? dy : 96 + (dy - 96) * 0.52;
  dragY.value = Math.max(0, resisted);
}

function handleTouchEnd() {
  if (!trackingTouch) return;
  trackingTouch = false;
  if (!dragCommitted) return;

  const elapsed = Math.max(16, performance.now() - startTime);
  const velocity = dragY.value / elapsed;
  if (dragY.value > 88 || velocity > 0.48) {
    dismissMs.value = Math.max(160, Math.min(260, Math.round(280 - velocity * 140)));
    dragState.value = 'dismiss';
    window.setTimeout(() => {
      if (dialogRef.value?.open) dialogRef.value.close();
      dragState.value = 'idle';
      dragY.value = 0;
      emit('update:open', false);
      emit('close');
    }, dismissMs.value);
  } else {
    dragState.value = 'settling';
    dragY.value = 0;
    window.setTimeout(() => {
      if (dragState.value === 'settling') dragState.value = 'idle';
    }, 250);
  }
}

const dialogClasses = computed(() => [
  'edu-modal',
  props.modalClass,
  {
    'center-spring': props.centerSpring && !props.drawer,
    drawer: props.drawer,
    'frosted-sheet': props.frostedSheet,
    'sheet-dismiss': dragState.value === 'dismiss',
    'sheet-dragging': dragState.value === 'dragging',
    'sheet-settling': dragState.value === 'settling',
    'swipe-sheet': props.swipeToClose,
    wide: props.wide,
  },
]);

const dragStyle = computed(() => {
  if (dragState.value === 'dragging') {
    return { transform: `translate3d(0, ${dragY.value}px, 0)` };
  }
  if (dragState.value === 'dismiss') {
    return { '--sheet-dismiss-ms': `${dismissMs.value}ms` };
  }
  return undefined;
});

onBeforeUnmount(() => {
  if (closeTimer) window.clearTimeout(closeTimer);
  if (dialogRef.value?.open) dialogRef.value.close();
});
</script>

<template>
  <dialog
    ref="dialogRef"
    role="dialog"
    aria-modal="true"
    :class="dialogClasses"
    :data-closing="closing ? 'true' : undefined"
    :style="dragStyle"
    @cancel="handleCancel"
    @click="handleBackdropClick"
  >
    <div
      class="edu-modal-inside"
      @touchstart.passive="handleTouchStart"
      @touchmove="handleTouchMove"
      @touchend="handleTouchEnd"
    >
      <div v-if="props.swipeToClose" class="edu-sheet-handle" aria-hidden="true" />
      <header class="edu-modal-head">
        <div>
          <p v-if="props.eyebrow" class="edu-muted" style="margin: 0 0 2px; font-size: 11px;">
            {{ props.eyebrow }}
          </p>
          <h2>{{ props.title }}</h2>
        </div>
        <div style="display: flex; align-items: center; gap: 8px;">
          <slot name="head-extra" />
          <button
            type="button"
            class="edu-icon-btn"
            aria-label="关闭弹窗"
            :disabled="props.closeDisabled"
            @click="requestClose"
          >
            <X :size="16" />
          </button>
        </div>
      </header>
      <div ref="bodyRef" class="edu-modal-body">
        <slot />
      </div>
    </div>
  </dialog>
</template>
