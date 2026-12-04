<script setup lang="ts">
import { computed, watchEffect } from 'vue';
import type { HoldCardId, HoldMenuItem, LiftedState } from './useMobileCardHold';

const props = defineProps<{
  lifted: LiftedState | null;
  items: HoldMenuItem[];
  canDismissFromBackdrop: () => boolean;
}>();

const emit = defineEmits<{
  (e: 'dismiss'): void;
  (e: 'setMenuEl', el: HTMLElement | null): void;
  (e: 'syncItems', items: HoldMenuItem[]): void;
}>();

watchEffect(() => {
  emit('syncItems', props.items);
});

const isDismissing = computed(() => props.lifted?.phase === 'dismissing');

const stageStyle = computed(() => {
  const cur = props.lifted;
  if (!cur) return {};
  const tx = isDismissing.value ? cur.dropX : cur.dragX;
  const ty = isDismissing.value ? cur.dropY : cur.dragY;
  return {
    left: `${cur.rect.left}px`,
    top: `${cur.displayTop}px`,
    width: `${cur.rect.width}px`,
    height: `${cur.rect.height}px`,
    transform: `translate3d(${tx}px, ${ty}px, 0)`,
  };
});

const menuStyle = computed(() => {
  const cur = props.lifted;
  if (!cur) return {};
  const winW = typeof window !== 'undefined' ? window.innerWidth : 390;
  const winH = typeof window !== 'undefined' ? window.innerHeight : 844;
  const menuWidth = Math.min(236, Math.max(196, cur.rect.width - 12));
  const menuLeft = Math.min(Math.max(12, cur.rect.left + 8), winW - menuWidth - 12);
  if (cur.menuSide === 'bottom') {
    return {
      left: `${menuLeft}px`,
      top: `${cur.displayTop + cur.rect.height + 12}px`,
      width: `${menuWidth}px`,
    };
  }
  return {
    left: `${menuLeft}px`,
    bottom: `${winH - cur.displayTop + 12}px`,
    width: `${menuWidth}px`,
  };
});

function handleBackdropClick(e: MouseEvent) {
  if (e.target === e.currentTarget && props.canDismissFromBackdrop()) {
    emit('dismiss');
  }
}

function handleSelect(item: HoldMenuItem) {
  emit('dismiss');
  window.setTimeout(() => item.onSelect(), 40);
}
</script>

<template>
  <Teleport to="body">
    <div
      v-if="lifted"
      class="edu-hold-overlay"
      :class="{
        'is-dismissing': isDismissing,
        'is-lifted': !isDismissing,
        'is-dragging': lifted.dragging,
        'is-reordering': lifted.reordering,
      }"
      role="presentation"
      @click="handleBackdropClick"
    >
      <div class="edu-hold-stage" :style="stageStyle">
        <div class="edu-hold-floating-card" :aria-hidden="isDismissing">
          <slot :id="lifted.id as HoldCardId" />
        </div>
      </div>
      <div
        :ref="(el) => emit('setMenuEl', el as HTMLElement | null)"
        class="edu-hold-menu"
        :class="`side-${lifted.menuSide}`"
        :style="menuStyle"
        role="menu"
        aria-label="卡片快捷菜单"
      >
        <button
          v-for="(item, idx) in items"
          :key="item.id"
          type="button"
          role="menuitem"
          :data-hold-menu-idx="idx"
          class="edu-hold-menu-item"
          :class="{ 'is-highlighted': lifted.highlightIdx === idx, 'is-danger': item.danger }"
          @click="handleSelect(item)"
        >
          <span class="edu-hold-menu-icon" aria-hidden="true">
            <slot name="icon" :item-id="item.id" />
          </span>
          <span>{{ item.label }}</span>
        </button>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.edu-hold-overlay {
  position: fixed;
  inset: 0;
  z-index: 1200;
  background: rgba(15, 23, 42, 0.42);
  -webkit-backdrop-filter: blur(14px) saturate(135%);
  backdrop-filter: blur(14px) saturate(135%);
  transition:
    background-color 240ms ease-out,
    backdrop-filter 240ms ease-out,
    opacity 220ms ease-out;
  touch-action: none;
  user-select: none;
  -webkit-user-select: none;
  -webkit-touch-callout: none;
  @starting-style {
    opacity: 0;
    background: rgba(15, 23, 42, 0);
    backdrop-filter: blur(0px);
  }
}

.edu-hold-overlay.is-dismissing {
  opacity: 0;
  background: rgba(15, 23, 42, 0);
  -webkit-backdrop-filter: blur(0px);
  backdrop-filter: blur(0px);
  pointer-events: none;
}

.edu-hold-stage {
  position: fixed;
  z-index: 1;
  pointer-events: none;
  will-change: transform;
  transform-origin: center center;
}

.edu-hold-overlay:not(.is-dragging) .edu-hold-stage {
  transition: transform 280ms cubic-bezier(0.22, 1.18, 0.36, 1);
}

.edu-hold-overlay.is-dismissing .edu-hold-stage {
  transition: transform 260ms cubic-bezier(0.22, 1.1, 0.36, 1);
}

.edu-hold-floating-card {
  width: 100%;
  height: 100%;
  pointer-events: auto;
  transform: scale(1.04);
  transform-origin: center center;
  border-radius: 22px;
  box-shadow:
    0 28px 64px -10px rgba(15, 29, 52, 0.38),
    0 12px 26px rgba(15, 29, 52, 0.2);
  transition:
    transform 290ms cubic-bezier(0.22, 1.26, 0.36, 1),
    box-shadow 260ms ease-out;
  will-change: transform, box-shadow;
  @starting-style {
    transform: scale(0.97);
    box-shadow:
      0 8px 24px rgba(15, 29, 52, 0.18),
      0 2px 8px rgba(15, 29, 52, 0.1);
  }
}

.edu-hold-floating-card :deep(> *) {
  height: 100%;
  margin: 0;
  pointer-events: none;
}

.edu-hold-overlay.is-dismissing .edu-hold-floating-card {
  transform: scale(1);
  box-shadow:
    0 6px 18px rgba(15, 29, 52, 0.14),
    0 2px 6px rgba(15, 29, 52, 0.08);
  transition:
    transform 240ms cubic-bezier(0.22, 1.08, 0.36, 1),
    box-shadow 240ms ease-out;
}

.edu-hold-menu {
  position: fixed;
  z-index: 2;
  display: flex;
  flex-direction: column;
  padding: 6px;
  gap: 3px;
  border-radius: 18px;
  border: 1px solid hsl(var(--border));
  background: color-mix(in srgb, hsl(var(--card)) 94%, transparent);
  -webkit-backdrop-filter: blur(22px) saturate(165%);
  backdrop-filter: blur(22px) saturate(165%);
  box-shadow: 0 18px 42px rgba(2, 8, 20, 0.28);
  transform-origin: top left;
  transition:
    transform 290ms cubic-bezier(0.22, 1.32, 0.36, 1),
    opacity 180ms ease-out;
  will-change: transform, opacity;
  @starting-style {
    opacity: 0;
    transform: scale(0.84) translateY(-8px);
  }
}

.edu-hold-menu.side-top {
  transform-origin: bottom left;
  @starting-style {
    opacity: 0;
    transform: scale(0.84) translateY(8px);
  }
}

.edu-hold-overlay.is-reordering .edu-hold-menu {
  opacity: 0.24;
  transform: scale(0.92);
  pointer-events: none;
}

.edu-hold-overlay.is-dismissing .edu-hold-menu {
  opacity: 0;
  transform: scale(0.88) translateY(-4px);
  transition:
    transform 160ms ease-in,
    opacity 150ms ease-in;
}

.edu-hold-overlay.is-dismissing .edu-hold-menu.side-top {
  transform: scale(0.88) translateY(4px);
}

.edu-hold-menu-item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 10px 12px;
  border: 0;
  border-radius: 12px;
  background: transparent;
  color: hsl(var(--foreground));
  font-size: 13.5px;
  font-weight: 500;
  text-align: left;
  cursor: pointer;
  transition:
    background-color 120ms ease,
    color 120ms ease,
    transform 140ms cubic-bezier(0.22, 1.2, 0.36, 1);
}

.edu-hold-menu-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: 8px;
  background: hsl(var(--primary) / 0.12);
  color: hsl(var(--primary));
  flex-shrink: 0;
  transition:
    background-color 120ms ease,
    color 120ms ease;
}

.edu-hold-menu-item.is-highlighted,
.edu-hold-menu-item:hover {
  background: hsl(var(--primary) / 0.14);
  color: hsl(var(--primary));
  transform: scale(1.015);
}

.edu-hold-menu-item.is-highlighted .edu-hold-menu-icon,
.edu-hold-menu-item:hover .edu-hold-menu-icon {
  background: hsl(var(--primary));
  color: hsl(var(--primary-foreground));
}
</style>
