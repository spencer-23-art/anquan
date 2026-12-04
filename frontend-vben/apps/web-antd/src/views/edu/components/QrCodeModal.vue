<script setup lang="ts">
import { ref } from 'vue';
import { QRCode, message } from 'ant-design-vue';
import { Copy, RefreshCw } from '@vben/icons';
import { formatEduDate } from '#/api/edu';
import EduModal from './EduModal.vue';

const props = withDefaults(
  defineProps<{
    open: boolean;
    title: string;
    subtitle?: string;
    url: string;
    expiresAt?: string;
    loading?: boolean;
  }>(),
  {
    subtitle: '',
    expiresAt: '',
    loading: false,
  },
);

const emit = defineEmits<{
  (e: 'update:open', value: boolean): void;
  (e: 'regenerate'): void;
}>();

const copying = ref(false);

async function copyUrl() {
  if (!props.url || copying.value) return;
  copying.value = true;
  try {
    await navigator.clipboard.writeText(props.url);
    message.success('链接已复制到剪贴板');
  } catch {
    message.warning('请长按或选中下方链接手动复制');
  } finally {
    copying.value = false;
  }
}
</script>

<template>
  <EduModal
    :open="open"
    :title="title"
    eyebrow="WORKER / INVITE QR"
    center-spring
    swipe-to-close
    @update:open="emit('update:open', $event)"
  >
    <div style="display: flex; flex-direction: column; align-items: center; gap: 14px; text-align: center; padding: 6px 0;">
      <p v-if="subtitle" class="edu-muted" style="margin: 0; font-size: 13px;">{{ subtitle }}</p>

      <div style="padding: 12px; border-radius: 14px; background: #fff; border: 1px solid var(--edu-line); box-shadow: var(--edu-shadow);">
        <QRCode v-if="url" :value="url" :size="216" :bordered="false" />
        <div v-else style="width: 216px; height: 216px; display: grid; place-items: center; color: #64748b; font-size: 13px;">
          正在生成二维码…
        </div>
      </div>

      <span v-if="expiresAt" class="edu-badge blue">有效期至 {{ formatEduDate(expiresAt, true) }}</span>

      <div v-if="url" class="edu-field" style="width: 100%; margin-bottom: 0;">
        <div class="edu-field-control label-raised">
          <input :value="url" readonly class="edu-mono" style="font-size: 11.5px;" @focus="($event.target as HTMLInputElement).select()" />
          <label>访问入口链接</label>
        </div>
      </div>

      <div class="edu-form-footer" style="width: 100%; justify-content: center; border-top: 0; padding-top: 4px;">
        <button type="button" class="edu-btn" :disabled="!url || copying" @click="copyUrl">
          <Copy :size="14" /> {{ copying ? '复制中…' : '复制链接' }}
        </button>
        <button type="button" class="edu-btn primary" :disabled="loading" @click="emit('regenerate')">
          <RefreshCw :size="14" :class="{ 'edu-spin': loading }" /> 重新生成
        </button>
      </div>
    </div>
  </EduModal>
</template>
