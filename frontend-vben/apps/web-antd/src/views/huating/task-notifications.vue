<script setup lang="ts">
import { onDeactivated, onUnmounted, ref } from 'vue';
import { onBeforeRouteLeave } from 'vue-router';

import { Page } from '@vben/common-ui';
import { Copy, LockKeyhole } from '@vben/icons';
import { Button, Card, InputPassword } from 'ant-design-vue';

import { requestClient } from '#/api/request';

type DeviceKind = 'web' | 'android';
const key = ref('');
const kind = ref<DeviceKind>();
const pending = ref<DeviceKind>();
const feedback = ref('');
let requestId = 0;

function clear() {
  requestId++;
  key.value = '';
  kind.value = undefined;
  pending.value = undefined;
  feedback.value = '';
}

onBeforeRouteLeave(clear);
onDeactivated(clear);
onUnmounted(clear);

async function issue(value: DeviceKind) {
  clear();
  const id = requestId;
  pending.value = value;
  try {
    const result = await requestClient.post<{ deviceKey: string }>('/enterprise-push/devices', { kind: value });
    if (id === requestId) {
      key.value = result.deviceKey;
      kind.value = value;
    }
  } catch {
    // The request client reports errors without exposing a device key.
  } finally {
    if (id === requestId) pending.value = undefined;
  }
}

async function copy() {
  try {
    await navigator.clipboard.writeText(key.value);
    feedback.value = '已复制';
  } catch {
    feedback.value = '无法访问剪贴板';
  }
}
</script>

<template>
  <Page title="任务通知">
    <Card title="通知设备">
      <div class="flex flex-wrap items-center gap-3">
        <Button :disabled="!!pending" :loading="pending === 'web'" @click="issue('web')">
          <LockKeyhole :size="15" aria-hidden="true" /> 签发 Web 密钥
        </Button>
        <Button :disabled="!!pending" :loading="pending === 'android'" @click="issue('android')">
          <LockKeyhole :size="15" aria-hidden="true" /> 签发 Android 密钥
        </Button>
        <a href="/enterprise-push/" class="text-primary">打开通知中心</a>
      </div>
      <div v-if="key" class="mt-4 grid max-w-md gap-2">
        <label for="notification-device-key">{{ kind === 'web' ? 'Web' : 'Android' }} 一次性密钥</label>
        <InputPassword id="notification-device-key" :value="key" readonly autocomplete="off" spellcheck="false" />
        <div class="flex flex-wrap items-center gap-3">
          <Button @click="copy"><Copy :size="15" aria-hidden="true" /> 复制密钥</Button>
          <span role="status">{{ feedback }}</span>
        </div>
      </div>
    </Card>
  </Page>
</template>
