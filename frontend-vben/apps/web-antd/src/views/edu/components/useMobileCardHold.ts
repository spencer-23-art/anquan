import { onBeforeUnmount, onMounted, ref, watch, type CSSProperties } from 'vue';

export type HoldCardId = 'people' | 'education' | 'trend' | 'companies';

export const DEFAULT_CARD_ORDER: HoldCardId[] = ['people', 'education', 'trend', 'companies'];

const STORAGE_KEY = 'zhuan-dashboard-card-order';

export interface HoldMenuItem {
  id: string;
  label: string;
  danger?: boolean;
  onSelect: () => void;
}

export interface LiftedState {
  id: HoldCardId;
  rect: { left: number; top: number; width: number; height: number };
  displayTop: number;
  menuSide: 'bottom' | 'top';
  phase: 'lifted' | 'dismissing';
  dragX: number;
  dragY: number;
  dropX: number;
  dropY: number;
  dragging: boolean;
  reordering: boolean;
  highlightIdx: number;
}

function loadCardOrder(): HoldCardId[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return [...DEFAULT_CARD_ORDER];
    const parsed = JSON.parse(raw);
    if (
      Array.isArray(parsed) &&
      parsed.length === DEFAULT_CARD_ORDER.length &&
      DEFAULT_CARD_ORDER.every((id) => parsed.includes(id))
    ) {
      return parsed as HoldCardId[];
    }
  } catch {
    /* ignore storage errors */
  }
  return [...DEFAULT_CARD_ORDER];
}

function isMobileGestureTarget(pointerType: string) {
  if (pointerType === 'touch' || pointerType === 'pen') return true;
  return typeof window !== 'undefined' && window.innerWidth <= 767;
}

function vibrate(ms: number) {
  try {
    navigator.vibrate?.(ms);
  } catch {
    /* vibration unsupported */
  }
}

export function useMobileCardHold() {
  const cardOrder = ref<HoldCardId[]>(loadCardOrder());
  const chargingId = ref<HoldCardId | null>(null);
  const lifted = ref<LiftedState | null>(null);

  const cardEls: Record<HoldCardId, HTMLElement | null> = {
    people: null,
    education: null,
    trend: null,
    companies: null,
  };
  const menuEl = ref<HTMLElement | null>(null);
  const currentMenuItems = ref<HoldMenuItem[]>([]);

  let gesture: {
    id: HoldCardId;
    pointerId: number;
    startX: number;
    startY: number;
    pointerType: string;
    chargeTimer: number;
    liftTimer: number;
    lastSwapAt: number;
    active: boolean;
  } | null = null;

  let suppressClickUntil = 0;
  let ignoreBackdropUntil = 0;
  let dismissTimer = 0;

  function saveOrder(next: HoldCardId[]) {
    cardOrder.value = next;
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    } catch {
      /* ignore storage errors */
    }
  }

  function promoteCardToTop(id: HoldCardId) {
    saveOrder([id, ...cardOrder.value.filter((item) => item !== id)]);
  }

  function resetCardOrder() {
    saveOrder([...DEFAULT_CARD_ORDER]);
  }

  function dismiss() {
    const cur = lifted.value;
    if (!cur || cur.phase === 'dismissing') return;
    window.clearTimeout(dismissTimer);

    const slotEl = cardEls[cur.id];
    const slotRect = slotEl?.getBoundingClientRect();
    const dropX = slotRect ? slotRect.left - cur.rect.left : 0;
    const dropY = slotRect ? slotRect.top - cur.displayTop : 0;

    lifted.value = {
      ...cur,
      phase: 'dismissing',
      dragging: false,
      reordering: false,
      highlightIdx: -1,
      dropX,
      dropY,
    };

    dismissTimer = window.setTimeout(() => {
      lifted.value = null;
    }, 260);
  }

  function clearPendingHold() {
    if (gesture) {
      window.clearTimeout(gesture.chargeTimer);
      window.clearTimeout(gesture.liftTimer);
      gesture = null;
    }
    chargingId.value = null;
  }

  function maybeSwapOrder(draggedId: HoldCardId, clientY: number) {
    const now = performance.now();
    if (gesture && now - gesture.lastSwapAt < 180) return;

    const currentOrder = cardOrder.value;
    const curIdx = currentOrder.indexOf(draggedId);
    if (curIdx < 0) return;

    for (let i = 0; i < currentOrder.length; i++) {
      if (i === curIdx) continue;
      const otherId = currentOrder[i];
      if (!otherId) continue;
      const otherEl = cardEls[otherId];
      if (!otherEl) continue;
      const r = otherEl.getBoundingClientRect();
      const midY = r.top + r.height * 0.5;
      if ((i < curIdx && clientY < midY + 12) || (i > curIdx && clientY > midY - 12)) {
        const next = [...currentOrder];
        next.splice(curIdx, 1);
        next.splice(i, 0, draggedId);
        if (gesture) gesture.lastSwapAt = now;
        vibrate(8);
        saveOrder(next);
        break;
      }
    }
  }

  function hitTestMenu(clientX: number, clientY: number) {
    const el = menuEl.value;
    if (!el) return -1;
    const mRect = el.getBoundingClientRect();
    if (
      clientX < mRect.left - 12 ||
      clientX > mRect.right + 12 ||
      clientY < mRect.top - 8 ||
      clientY > mRect.bottom + 12
    ) {
      return -1;
    }
    const items = el.querySelectorAll<HTMLElement>('[data-hold-menu-idx]');
    for (let i = 0; i < items.length; i++) {
      const node = items[i];
      if (!node) continue;
      const r = node.getBoundingClientRect();
      if (
        clientX >= r.left - 10 &&
        clientX <= r.right + 10 &&
        clientY >= r.top - 5 &&
        clientY <= r.bottom + 5
      ) {
        return i;
      }
    }
    return -1;
  }

  function onKeyDown(e: KeyboardEvent) {
    if (e.key === 'Escape' && lifted.value?.phase === 'lifted') {
      e.preventDefault();
      dismiss();
    }
  }

  function preventTouchScroll(e: TouchEvent) {
    if (lifted.value?.phase === 'lifted' && gesture?.active) {
      e.preventDefault();
    }
  }

  watch(
    () => lifted.value?.phase,
    (phase) => {
      if (phase === 'lifted') {
        window.addEventListener('keydown', onKeyDown);
        window.addEventListener('touchmove', preventTouchScroll, { passive: false });
      } else {
        window.removeEventListener('keydown', onKeyDown);
        window.removeEventListener('touchmove', preventTouchScroll);
      }
    },
  );

  function onPointerMove(e: PointerEvent) {
    if (!gesture || e.pointerId !== gesture.pointerId) return;
    const cur = lifted.value;
    if (!cur || cur.phase !== 'lifted') {
      const dist = Math.hypot(e.clientX - gesture.startX, e.clientY - gesture.startY);
      if (dist > 11) {
        clearPendingHold();
      }
      return;
    }

    const menuIdx = hitTestMenu(e.clientX, e.clientY);
    if (menuIdx >= 0) {
      if (cur.highlightIdx !== menuIdx) vibrate(6);
      lifted.value = { ...cur, highlightIdx: menuIdx, reordering: false };
      return;
    }

    const rawDx = e.clientX - gesture.startX;
    const rawDy = e.clientY - gesture.startY;
    const clampedDx = Math.max(-52, Math.min(52, rawDx * 0.65));
    const clampedDy = Math.max(-240, Math.min(240, rawDy * 0.92));
    const activelyReordering = Math.abs(rawDy) > 22;
    if (activelyReordering) {
      maybeSwapOrder(cur.id, e.clientY);
    }

    lifted.value = {
      ...cur,
      dragX: clampedDx,
      dragY: clampedDy,
      reordering: activelyReordering,
      highlightIdx: -1,
    };
  }

  function onPointerUp(e: PointerEvent) {
    if (!gesture || e.pointerId !== gesture.pointerId) return;
    const cur = lifted.value;
    window.clearTimeout(gesture.chargeTimer);
    window.clearTimeout(gesture.liftTimer);
    gesture = null;
    chargingId.value = null;

    if (!cur || cur.phase !== 'lifted') return;

    const releaseIdx = hitTestMenu(e.clientX, e.clientY);
    const chosenIdx = releaseIdx >= 0 ? releaseIdx : cur.highlightIdx;
    const chosenItem = chosenIdx >= 0 ? currentMenuItems.value[chosenIdx] : undefined;
    if (chosenItem) {
      suppressClickUntil = performance.now() + 350;
      dismiss();
      window.setTimeout(() => chosenItem.onSelect(), 40);
      return;
    }

    ignoreBackdropUntil = performance.now() + 380;
    const slotEl = cardEls[cur.id];
    const slotRect = slotEl?.getBoundingClientRect();
    lifted.value = {
      ...cur,
      dragging: false,
      reordering: false,
      highlightIdx: -1,
      rect: slotRect
        ? {
            left: slotRect.left,
            top: slotRect.top,
            width: slotRect.width,
            height: slotRect.height,
          }
        : cur.rect,
      dragX: 0,
      dragY: 0,
    };
  }

  function onPointerCancel(e: PointerEvent) {
    if (!gesture || e.pointerId !== gesture.pointerId) return;
    if (!lifted.value) {
      clearPendingHold();
    } else {
      onPointerUp(e);
    }
  }

  onMounted(() => {
    window.addEventListener('pointermove', onPointerMove);
    window.addEventListener('pointerup', onPointerUp);
    window.addEventListener('pointercancel', onPointerCancel);
  });

  onBeforeUnmount(() => {
    window.clearTimeout(dismissTimer);
    clearPendingHold();
    window.removeEventListener('keydown', onKeyDown);
    window.removeEventListener('touchmove', preventTouchScroll);
    window.removeEventListener('pointermove', onPointerMove);
    window.removeEventListener('pointerup', onPointerUp);
    window.removeEventListener('pointercancel', onPointerCancel);
  });

  function setCardRef(id: HoldCardId, el: unknown) {
    cardEls[id] = el instanceof HTMLElement ? el : null;
  }

  function cardStyle(id: HoldCardId): CSSProperties {
    const idx = cardOrder.value.indexOf(id);
    return { '--mobile-order': idx >= 0 ? idx + 1 : 1 } as CSSProperties;
  }

  function onCardPointerDown(id: HoldCardId, e: PointerEvent) {
    if (e.button !== 0 && e.pointerType === 'mouse') return;
    if (!isMobileGestureTarget(e.pointerType)) return;
    if (lifted.value) return;

    clearPendingHold();
    const startX = e.clientX;
    const startY = e.clientY;
    const pointerId = e.pointerId;
    const pointerType = e.pointerType;

    const chargeTimer = window.setTimeout(() => {
      if (gesture?.pointerId === pointerId) {
        chargingId.value = id;
      }
    }, 80);

    const liftTimer = window.setTimeout(() => {
      if (!gesture || gesture.pointerId !== pointerId) return;
      const el = cardEls[id];
      if (!el) return;

      const r = el.getBoundingClientRect();
      const vh = window.innerHeight;
      const estMenuH = 192;
      const margin = 14;
      let menuSide: 'bottom' | 'top' = 'bottom';
      let displayTop = r.top;

      if (r.bottom + estMenuH + margin <= vh) {
        menuSide = 'bottom';
        displayTop = Math.max(margin, r.top);
      } else if (r.top - estMenuH - margin >= 0) {
        menuSide = 'top';
        displayTop = Math.min(r.top, vh - r.height - margin);
      } else {
        menuSide = 'bottom';
        displayTop = Math.max(margin, Math.min(r.top, vh - r.height - estMenuH - margin));
      }

      gesture.active = true;
      suppressClickUntil = performance.now() + 800;
      vibrate(14);
      chargingId.value = null;
      lifted.value = {
        id,
        rect: { left: r.left, top: r.top, width: r.width, height: r.height },
        displayTop,
        menuSide,
        phase: 'lifted',
        dragX: 0,
        dragY: 0,
        dropX: 0,
        dropY: 0,
        dragging: true,
        reordering: false,
        highlightIdx: -1,
      };
    }, 400);

    gesture = {
      id,
      pointerId,
      startX,
      startY,
      pointerType,
      chargeTimer,
      liftTimer,
      lastSwapAt: 0,
      active: false,
    };
  }

  function onCardContextMenu(e: MouseEvent) {
    if (typeof window !== 'undefined' && window.innerWidth <= 767) {
      e.preventDefault();
    }
  }

  function onCardClickCapture(e: MouseEvent) {
    if (performance.now() < suppressClickUntil) {
      e.preventDefault();
      e.stopPropagation();
    }
  }

  return {
    cardOrder,
    chargingId,
    lifted,
    menuEl,
    currentMenuItems,
    canDismissFromBackdrop: () => performance.now() >= ignoreBackdropUntil,
    setCardRef,
    cardStyle,
    onCardPointerDown,
    onCardContextMenu,
    onCardClickCapture,
    dismiss,
    promoteCardToTop,
    resetCardOrder,
  };
}
