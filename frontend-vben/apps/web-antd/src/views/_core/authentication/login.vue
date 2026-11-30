<script lang="ts" setup>
import { reactive, ref } from 'vue';
import { Alert, Button, Checkbox, Form, FormItem, Input, InputPassword } from 'ant-design-vue';
import { useAuthStore } from '#/store';

defineOptions({ name: 'Login' });
const auth = useAuthStore();
const form = reactive({ username: '', password: '', remember: false });
const error = ref('');

function loginError(reason: unknown) {
  const failure = reason as { code?: string; detail?: unknown } | null;
  switch (failure?.detail) {
    case 'Login locked temporarily after too many failed attempts':
      return '登录失败次数过多，账号暂时锁定，请等待 10 分钟后再试。';
    case 'Invalid username or password':
      return '用户名或密码错误，请核对后重试。';
  }
  if (typeof failure?.detail === 'string' && failure.detail.startsWith('Account is not approved')) {
    return '账号尚未通过审核或已被停用，请联系管理员。';
  }
  if (failure?.code === 'ERR_NETWORK' || failure?.code === 'ECONNABORTED' || failure?.code === 'ETIMEDOUT') {
    return '无法连接登录服务，请检查网络后重试。';
  }
  return '暂时无法登录，请稍后重试。';
}

async function submit() {
  if (auth.loginLoading) return;
  error.value = '';
  try {
    await auth.authLogin(form);
  } catch (reason) {
    error.value = loginError(reason);
  }
}
</script>

<template>
  <section class="w-full">
    <h1 class="mb-6 text-2xl font-semibold">登录华庭建设</h1>
    <Alert v-if="error" class="mb-4" type="error" :message="error" show-icon />
    <Form layout="vertical" :model="form" @finish="submit">
      <FormItem label="用户名" name="username" :rules="[{ required: true, message: '请输入用户名' }]">
        <Input v-model:value="form.username" size="large" autocomplete="username" autocorrect="off" autocapitalize="none" :spellcheck="false" />
      </FormItem>
      <FormItem label="密码" name="password" :rules="[{ required: true, message: '请输入密码' }]">
        <InputPassword v-model:value="form.password" size="large" autocomplete="current-password" />
      </FormItem>
      <div class="mb-4 flex flex-wrap justify-between gap-2">
        <Checkbox v-model:checked="form.remember">保持登录</Checkbox>
        <RouterLink class="text-primary" to="/auth/register">申请账号</RouterLink>
      </div>
      <Button block type="primary" size="large" html-type="submit" :loading="auth.loginLoading" :disabled="auth.loginLoading">登录</Button>
    </Form>
  </section>
</template>
