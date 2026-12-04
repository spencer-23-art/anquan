<script lang="ts" setup>
import { computed, onMounted, ref } from 'vue';
import { Page } from '@vben/common-ui';
import { preferences, updatePreferences } from '@vben/preferences';
import { useUserStore } from '@vben/stores';
import { Alert, Button, Card, Form, FormItem, Input, InputPassword, Radio, Select, Space, Switch, Tag, message } from 'ant-design-vue';
import { isSuperAdminRole } from '#/api/fieldwork';
import { requestClient } from '#/api/request';
interface Provider { id?: string; name: string; base_url: string; model: string; enabled: boolean; api_key?: string; api_key_masked?: string }
const userStore = useUserStore();
const isSuperAdmin = computed(() => isSuperAdminRole(userStore.userRoles));
const providers = ref<Provider[]>([]);
const defaultId = ref('');
const loading = ref(false);
const saving = ref(false);
const failed = ref(false);
const theme = computed({ get: () => preferences.theme.mode, set: (mode) => updatePreferences({ theme: { mode } }) });
async function load() {
  if (!isSuperAdmin.value) return;
  loading.value = true;
  failed.value = false;
  try {
    const data = await requestClient.get<{ providers: Provider[]; active_provider_id?: string }>('/ai/config');
    providers.value = (data.providers || []).map((item) => ({ ...item, api_key: '' }));
    defaultId.value = data.active_provider_id || '';
  } catch { failed.value = true; }
  finally { loading.value = false; }
}
function add() {
  if (!isSuperAdmin.value) return;
  providers.value.push({ id: crypto.randomUUID(), name: '', base_url: '', model: '', enabled: true, api_key: '' });
}
function remove(index: number) {
  if (!isSuperAdmin.value) return;
  if (providers.value[index]?.id === defaultId.value) defaultId.value = '';
  providers.value.splice(index, 1);
}
async function save() {
  if (!isSuperAdmin.value || saving.value || loading.value || failed.value) return;
  if (providers.value.some((item) => !item.name.trim() || !item.base_url.trim() || !item.model.trim())) {
    message.warning('请填写每个接口的名称、地址和模型');
    return;
  }
  saving.value = true;
  try {
    await requestClient.put('/ai/config', { providers: providers.value, active_provider_id: defaultId.value || null });
    await load();
    message.success('AI 接口配置已保存');
  } catch { /* Request errors are shown centrally. */ }
  finally { saving.value = false; }
}
onMounted(load);
</script>

<template>
  <Page title="系统设置">
    <Alert v-if="!isSuperAdmin" type="error" show-icon message="无权限访问系统设置" description="系统设置仅对超级管理员开放，其他角色无法查看或修改。" />
    <div v-else class="grid gap-4">
      <Card title="外观">
        <Radio.Group v-model:value="theme" option-type="button" button-style="solid"
          :options="[{ label: '浅色', value: 'light' }, { label: '深色', value: 'dark' }, { label: '跟随系统', value: 'auto' }]" />
      </Card>
      <Card title="AI 接口">
        <template #extra><Space><Button :loading="loading" @click="load">刷新</Button><Button type="primary" :disabled="failed || loading" @click="add">新增接口</Button></Space></template>
        <Alert v-if="failed" type="error" message="AI 配置加载失败，请刷新重试" />
        <Form v-else layout="vertical" :disabled="loading || saving" @finish="save">
          <FormItem label="默认接口">
            <Select v-model:value="defaultId" :options="providers.filter((p) => p.enabled).map((p) => ({ value: p.id, label: p.name || '未命名接口' }))" />
          </FormItem>
          <div class="grid gap-4 xl:grid-cols-2">
            <section v-for="(provider, index) in providers" :key="provider.id || index" class="border-border rounded-md border p-4">
              <div class="mb-3 flex flex-wrap justify-between gap-2">
                <strong>{{ provider.name || '新接口' }}</strong>
                <Space><Tag v-if="provider.id === defaultId" color="blue">默认</Tag>
                  <Switch v-model:checked="provider.enabled" aria-label="启用接口" />
                  <Button size="small" danger @click="remove(index)">移除</Button></Space>
              </div>
              <FormItem label="接口名称"><Input v-model:value="provider.name" /></FormItem>
              <FormItem label="接口地址"><Input v-model:value="provider.base_url" type="url" /></FormItem>
              <FormItem label="模型名称"><Input v-model:value="provider.model" /></FormItem>
              <FormItem label="API 密钥">
                <InputPassword v-model:value="provider.api_key" autocomplete="off" :placeholder="provider.api_key_masked ? '已配置，留空保留' : '输入 API 密钥'" />
              </FormItem>
            </section>
          </div>
          <Button class="mt-4" type="primary" html-type="submit" :loading="saving">保存配置</Button>
        </Form>
      </Card>
    </div>
  </Page>
</template>
