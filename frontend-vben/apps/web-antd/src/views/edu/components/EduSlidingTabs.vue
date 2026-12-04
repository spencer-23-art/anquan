<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';

export interface SlidingTabItem {
  key: string;
  label: string;
  count?: number;
}

const props = defineProps<{
  ariaLabel?: string;
  className?: string;
  items: SlidingTabItem[];
  value: string;
}>();

const emit = defineEmits<{
  change: [key: string];
  'update:value': [key: string];
}>();

const trackRef = ref<HTMLDivElement | null>(null);
const itemRefs = ref<Array<HTMLButtonElement | null>>([]);
const indicator = ref({ ready: false, width: 0, x: 0 });

let observer: ResizeObserver | null = null;

function setItemRef(index: number, el: unknown) {
  itemRefs.value[index] = el instanceof HTMLButtonElement ? el : null;
}

function updateIndicator() {
  const track = trackRef.value;
  if (!track) return;
  const activeIndex = props.items.findIndex((item) => item.key === props.value);
  const activeEl = activeIndex >= 0 ? itemRefs.value[activeIndex] : null;
  if (!activeEl) {
    indicator.value = { ready: false, width: 0, x: 0 };
    return;
  }
  indicator.value = {
    ready: true,
    width: activeEl.offsetWidth,
    x: activeEl.offsetLeft,
  };
}

function selectTab(key: string) {
  emit('update:value', key);
  emit('change', key);
}

watch(
  () => [props.value, props.items.length, props.items.map((i) => `${i.key}:${i.label}:${i.count ?? ''}`).join('|')],
  async () => {
    await nextTick();
    updateIndicator();
  },
);

onMounted(async () => {
  await nextTick();
  updateIndicator();
  requestAnimationFrame(updateIndicator);
  if (typeof ResizeObserver !== 'undefined' && trackRef.value) {
    observer = new ResizeObserver(() => updateIndicator());
    observer.observe(trackRef.value);
    for (const el of itemRefs.value) {
      if (el) observer.observe(el);
    }
  }
  window.addEventListener('resize', updateIndicator);
});

onBeforeUnmount(() => {
  observer?.disconnect();
  window.removeEventListener('resize', updateIndicator);
});
</script>

<template>
  <div
    ref="trackRef"
    :class="['edu-sliding-tabs', props.className]"
    role="tablist"
    :aria-label="props.ariaLabel || '切换选项卡'"
  >
    <span
      aria-hidden="true"
      class="edu-sliding-tabs-indicator"
      :style="{
        opacity: indicator.ready ? 1 : 0,
        transform: `translate3d(${indicator.x}px, 0, 0)`,
        width: `${indicator.width}px`,
      }"
    />
    <button
      v-for="(item, index) in props.items"
      :key="item.key"
      :ref="(el) => setItemRef(index, el)"
      type="button"
      role="tab"
      :aria-selected="props.value === item.key"
      :class="['edu-sliding-tab-item', { active: props.value === item.key }]"
      @click="selectTab(item.key)"
    >
      <slot name="item" :item="item" :active="props.value === item.key">
        <span>{{ item.label }}</span>
        <span v-if="item.count !== undefined" class="edu-tab-count">{{ item.count }}</span>
      </slot>
    </button>
  </div>
</template>
