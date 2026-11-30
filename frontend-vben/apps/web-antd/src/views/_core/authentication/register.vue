<script lang="ts" setup>
import { reactive, ref } from 'vue';
import { Alert, Button, Form, FormItem, Input, InputPassword } from 'ant-design-vue';
import { baseRequestClient } from '#/api/request';

const form = reactive({ username: '', real_name: '', phone: '', password: '' });
const state = ref<'error' | 'success'>();
const tip = ref('');
const loading = ref(false);
async function submit() {
  loading.value = true;
  try {
    await baseRequestClient.post('/auth/register', { ...form, phone: form.phone.trim() || null });
    state.value = 'success';
    tip.value = '已提交申请，请等待管理员审核。';
  } catch (reason: any) {
    state.value = 'error';
    tip.value = reason?.detail === 'Username already exists' ? '该用户名已存在。' : '申请失败，请核对信息后重试。';
  } finally {
    loading.value = false;
  }
}
</script>

<template>
  <section class="w-full">
    <h1 class="mb-6 text-2xl font-semibold">申请账号</h1>
    <Alert v-if="state" class="mb-4" :type="state" :message="tip" show-icon />
    <Form layout="vertical" :model="form" @finish="submit">
      <FormItem label="用户名" name="username" :rules="[{ required: true, message: '请输入用户名' }]">
        <Input v-model:value="form.username" autocomplete="username" />
      </FormItem>
      <FormItem label="真实姓名" name="real_name" :rules="[{ required: true, message: '请输入真实姓名' }]">
        <Input v-model:value="form.real_name" autocomplete="name" />
      </FormItem>
      <FormItem label="手机号" name="phone">
        <Input v-model:value="form.phone" autocomplete="tel" />
      </FormItem>
      <FormItem label="密码" name="password" :rules="[{ required: true, pattern: /^[ -~]{6,}$/, message: '请输入至少 6 位英文、数字或符号' }]">
        <InputPassword v-model:value="form.password" autocomplete="new-password" />
      </FormItem>
      <Button block type="primary" html-type="submit" :loading="loading" :disabled="state === 'success'">提交审核</Button>
      <RouterLink class="mt-4 block text-center text-primary" to="/auth/login">返回登录</RouterLink>
    </Form>
  </section>
</template>
