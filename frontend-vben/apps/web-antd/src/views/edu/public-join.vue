<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { Check, LoaderCircle, LockKeyhole, ShieldCheck } from '@vben/icons';
import {
  setWorkerCsrf,
  workerGet,
  workerPost,
  type EduInviteContext,
  type EduPerson,
  type EduUser,
} from '#/api/edu';
import './edu-system.css';

const route = useRoute();
const router = useRouter();
const token = String(route.params.token || '');

const loading = ref(true);
const loadError = ref('');
const ctx = ref<EduInviteContext | null>(null);
const currentWorker = ref<EduUser | null>(null);

const busy = ref(false);
const actionError = ref('');
const successTitle = ref('');
const successDesc = ref('');
const consent = ref(false);

const regForm = reactive({
  name: '',
  id_card: '',
  phone: '',
  job: '普工',
  address: '',
  remark: '',
});

const stepIndex = computed(() => {
  if (successTitle.value) return 2;
  if (ctx.value) return 1;
  return 0;
});

async function enterWorker() {
  busy.value = true;
  actionError.value = '';
  try {
    const res = await workerPost<EduUser & { resume_attempt_id?: string | null }>('/public/worker-login', { token });
    setWorkerCsrf(res.csrf || '');
    if (res.resume_attempt_id) {
      await router.replace(`/edu-worker/exam/${res.resume_attempt_id}`);
    } else {
      await router.replace('/edu-worker');
    }
  } catch (err: any) {
    actionError.value = err?.message || '无法进入工人学习考试入口';
  } finally {
    busy.value = false;
  }
}

onMounted(async () => {
  loading.value = true;
  loadError.value = '';
  try {
    const info = await workerGet<EduInviteContext>(`/public/invitation/${encodeURIComponent(token)}`);
    ctx.value = info;
    if (info.kind === 'worker') {
      await enterWorker();
      return;
    }
    if (info.kind === 'checkin') {
      try {
        const me = await workerGet<EduUser>('/auth/me');
        if (me?.csrf) setWorkerCsrf(me.csrf);
        currentWorker.value = me;
      } catch {
        currentWorker.value = null;
      }
    }
  } catch (err: any) {
    loadError.value = err?.message || '邀请链接无效或已过期，请联系安全员重新获取';
  } finally {
    loading.value = false;
  }
});

async function submitCheckin() {
  if (!currentWorker.value?.person_id) {
    actionError.value = '请先使用安全员发放的工人个人入口扫码登录后，再扫签到码';
    return;
  }
  busy.value = true;
  actionError.value = '';
  try {
    const person = await workerGet<EduPerson>(`/people/${currentWorker.value.person_id}`);
    const res = await workerPost<{ title: string }>('/event-checkin', {
      token,
      enrollment_id: person.enrollment_id,
    });
    successTitle.value = '现场签到已记录';
    successDesc.value = `已完成「${res.title}」现场签到，请全程参加培训。`;
  } catch (err: any) {
    actionError.value = err?.message || '签到失败';
  } finally {
    busy.value = false;
  }
}

async function submitRegister() {
  if (regForm.name.trim().length < 2) {
    actionError.value = '请填写真实姓名（至少 2 字）';
    return;
  }
  if (regForm.id_card.trim().length !== 18) {
    actionError.value = '请填写完整 18 位居民身份证号';
    return;
  }
  if (!consent.value) {
    actionError.value = '请勾选个人真实性及建档同意声明';
    return;
  }
  busy.value = true;
  actionError.value = '';
  try {
    await workerPost(`/public/register/${encodeURIComponent(token)}`, {
      name: regForm.name.trim(),
      id_card: regForm.id_card.trim().toUpperCase(),
      phone: regForm.phone.trim(),
      job: regForm.job.trim() || '普工',
      address: regForm.address.trim(),
      remark: regForm.remark.trim(),
    });
    successTitle.value = '入场登记已提交';
    successDesc.value = '您的个人档案已提交至工地安全员处，请联系安全员审核并拍证核验。';
  } catch (err: any) {
    actionError.value = err?.message || '提交登记失败，请核对信息';
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <div class="edu-scope edu-join-page">
    <div style="text-align: center; margin-bottom: 18px;">
      <span class="edu-eyebrow">WELCOME TO SITE</span>
      <h1 style="margin: 0; font-size: 22px; font-weight: 700;">华庭建设 · 三级安全教育</h1>
    </div>

    <div class="edu-join-card">
      <ol class="edu-steps">
        <li :class="{ done: stepIndex > 0, current: stepIndex === 0 }">
          <span><Check v-if="stepIndex > 0" :size="12" /><template v-else>1</template></span>
          扫码核验入口
        </li>
        <ChevronRight :size="13" style="color: var(--edu-ink-soft);" />
        <li :class="{ done: stepIndex > 1, current: stepIndex === 1 }">
          <span><Check v-if="stepIndex > 1" :size="12" /><template v-else>2</template></span>
          信息填报确认
        </li>
        <ChevronRight :size="13" style="color: var(--edu-ink-soft);" />
        <li :class="{ done: stepIndex === 2, current: stepIndex === 2 }">
          <span><Check v-if="stepIndex === 2" :size="12" /><template v-else>3</template></span>
          提交完成
        </li>
      </ol>

      <div v-if="loading" class="edu-loading">
        <LoaderCircle :size="22" class="edu-spin" />
        <span>正在识别扫码入口并建立安全会话…</span>
      </div>

      <div v-else-if="loadError" class="edu-empty">
        <span class="edu-empty-icon"><LockKeyhole :size="24" /></span>
        <h3>入口暂时不可用</h3>
        <p>{{ loadError }}</p>
      </div>

      <div v-else-if="successTitle" class="edu-empty">
        <span class="edu-empty-icon" style="background: var(--edu-success-bg); color: var(--edu-success);"><Check :size="26" /></span>
        <h3>{{ successTitle }}</h3>
        <p>{{ successDesc }}</p>
      </div>

      <template v-else-if="ctx?.kind === 'worker'">
        <div class="edu-empty">
          <span class="edu-empty-icon"><ShieldCheck :size="24" /></span>
          <h3>无法进入个人学习/考试入口</h3>
          <p>{{ actionError || '链接可能已失效' }}</p>
          <button type="button" class="edu-btn primary" :disabled="busy" @click="enterWorker">
            {{ busy ? '重试中…' : '重新尝试进入' }}
          </button>
        </div>
      </template>

      <template v-else-if="ctx?.kind === 'checkin'">
        <div style="display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 12px;">
          <span class="edu-badge blue">{{ ctx.project }}</span>
          <span v-if="ctx.team" class="edu-badge">{{ ctx.team }}</span>
        </div>
        <h2 style="margin: 0 0 6px; font-size: 18px;">现场集中培训签到</h2>
        <p class="edu-muted" style="margin: 0 0 14px;">请确认本人已实际到达培训现场，点击下方按钮确认签到。</p>

        <div v-if="!currentWorker" class="edu-banner error">
          请先扫描安全员发放的「工人个人入口二维码」登录后，再重新扫码签到。
        </div>
        <div v-if="actionError" class="edu-form-error">{{ actionError }}</div>

        <button v-if="currentWorker" type="button" class="edu-btn primary block" :disabled="busy" @click="submitCheckin">
          <Check :size="15" /> {{ busy ? '正在签到…' : '本人到场，确认签到' }}
        </button>
      </template>

      <template v-else-if="ctx?.kind === 'register'">
        <div style="display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 12px;">
          <span class="edu-badge blue">{{ ctx.project }}</span>
          <span v-if="ctx.team" class="edu-badge">{{ ctx.team }}</span>
        </div>
        <h2 style="margin: 0 0 14px; font-size: 18px;">工地人员自助登记</h2>

        <form @submit.prevent="submitRegister">
          <div class="edu-field">
            <div class="edu-field-control">
              <input v-model="regForm.name" placeholder="请输入真实姓名" required />
              <label>真实姓名 *</label>
            </div>
          </div>
          <div class="edu-field">
            <div class="edu-field-control">
              <input v-model="regForm.id_card" maxlength="18" class="edu-mono" placeholder="18 位居民身份证号" required />
              <label>身份证号 *</label>
            </div>
          </div>
          <div class="edu-form-grid">
            <div class="edu-field">
              <div class="edu-field-control">
                <input v-model="regForm.phone" type="tel" placeholder="常用手机号码" />
                <label>联系电话</label>
              </div>
            </div>
            <div class="edu-field">
              <div class="edu-field-control">
                <input v-model="regForm.job" placeholder="如：木工 / 钢筋工 / 普工" required />
                <label>工种 / 岗位 *</label>
              </div>
            </div>
          </div>
          <div class="edu-field">
            <div class="edu-field-control">
              <input v-model="regForm.address" placeholder="现住址或户籍地址" />
              <label>常住地址</label>
            </div>
          </div>

          <label style="display: flex; align-items: flex-start; gap: 8px; margin-bottom: 14px; font-size: 12.5px; line-height: 1.55; cursor: pointer;">
            <input v-model="consent" type="checkbox" style="margin-top: 3px; accent-color: var(--edu-primary);" />
            <span>以上为本人真实信息，同意用于本工地实名制管理、三级安全教育及档案保存。</span>
          </label>

          <div v-if="actionError" class="edu-form-error">{{ actionError }}</div>

          <button type="submit" class="edu-btn primary block" :disabled="busy">
            <Check :size="15" /> {{ busy ? '提交中…' : '提交登记，等待安全员审核' }}
          </button>
        </form>
      </template>
    </div>
  </div>
</template>
