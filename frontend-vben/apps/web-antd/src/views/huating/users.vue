<script lang="ts" setup>
import type { Person } from '#/api/fieldwork';
import { computed, reactive, ref } from 'vue';
import { Page } from '@vben/common-ui';
import { LockKeyhole, Plus, RotateCw } from '@vben/icons';
import { useUserStore } from '@vben/stores';
import { Alert, Button, Card, Form, FormItem, Input, Modal, Select, Space, Tag, message } from 'ant-design-vue';
import ResponsiveTable from './ResponsiveTable.vue';
import { areaOptions, createUser, getAreas, getUsers, resetUserPassword, roleColors, roleLabels } from '#/api/fieldwork';
import { requestClient } from '#/api/request';
import { useRecords } from './useRecords';

const users = useUserStore();
const { rows, loading, failed, load } = useRecords(() => getUsers());
const areas = useRecords(() => getAreas(true));

const search = ref('');
const statusFilter = ref('');
const roleFilter = ref('');

const editing = ref<Person>();
const createOpen = ref(false);
const resetTarget = ref<Person>();
const saving = ref(false);
const resetting = ref(false);

const editModel = reactive<{
  real_name: string;
  phone: string;
  role: string;
  status: string;
  managed_area_id?: number;
}>({ real_name: '', phone: '', role: 'inspector', status: 'pending' });

const createModel = reactive<{
  username: string;
  password: string;
  real_name: string;
  phone: string;
  role: string;
  status: string;
  managed_area_id?: number;
}>({ username: '', password: '', real_name: '', phone: '', role: 'inspector', status: 'approved' });

const resetModel = reactive({ new_password: '', confirm_password: '' });

const states: Record<string, string> = {
  pending: '待审核',
  approved: '已启用',
  rejected: '已驳回',
  suspended: '已停用',
};
const stateColors: Record<string, string> = {
  pending: 'orange',
  approved: 'green',
  rejected: 'red',
  suspended: 'default',
};

const roleHints: Record<string, string> = {
  admin: '管理员：主 admin 可管理所有用户、区域、AI 配置及工人档案；普通管理员在工人管理中只可查看和修改所属区域的档案。',
  project_manager: '项目经理：可进行安全/质量 AI 分析与任务下发、管理作业票与罚款；在工人管理中可编辑和上传所属区域档案（未绑定区域时仅主站任务默认管理全活跃区域）。',
  production_manager: '生产经理：兼顾统筹与一线执行，可下发及执行现场任务；在工人管理中仅可查看所绑定区域的资料。',
  inspector: '安全员：负责管辖区域安全巡检与作业票，在工人管理中可编辑和上传所属区域档案，需绑定负责区域。',
  constructor: '施工员：负责接收并执行管辖区域质量检查任务；在工人管理中仅可查看所绑定区域的资料。',
  external: '其他单位：按分配区域查阅与提交作业许可；在工人管理中仅可查看所绑定区域的资料。',
};

const statusOptions = Object.entries(states).map(([value, label]) => ({ value, label }));
const roles = Object.entries(roleLabels).map(([value, label]) => ({ value, label }));
const allAreas = computed(() => areaOptions(areas.rows.value));
const areaNameMap = computed(() => new Map(areas.rows.value.map((item) => [item.id, item.name])));

const pendingCount = computed(() => rows.value.filter((row) => row.status === 'pending').length);
const roleStats = computed(() =>
  roles.map((r) => ({
    ...r,
    count: rows.value.filter((row) => row.role === r.value).length,
  })),
);

const list = computed(() => {
  const kw = search.value.trim().toLowerCase();
  return rows.value.filter((row) => {
    if (statusFilter.value && row.status !== statusFilter.value) return false;
    if (roleFilter.value && row.role !== roleFilter.value) return false;
    if (!kw) return true;
    return [row.real_name, row.username, row.phone || ''].join(' ').toLowerCase().includes(kw);
  });
});

const columns = [
  { title: '姓名', dataIndex: 'real_name', width: 110 },
  { title: '账号', dataIndex: 'username', width: 130 },
  { title: '手机号', key: 'phone', width: 120 },
  { title: '岗位', key: 'role', width: 110 },
  { title: '负责区域', key: 'area', width: 160 },
  { title: '状态', key: 'status', width: 90 },
  { title: '操作', key: 'action', width: 250 },
];

function areaLabel(person: Person) {
  if (person.managed_area_id) {
    return areaNameMap.value.get(person.managed_area_id) || `区域 #${person.managed_area_id}`;
  }
  if (person.role === 'admin' || person.role === 'project_manager' || person.role === 'production_manager') {
    return '全部活跃区域';
  }
  return '未绑定区域';
}

function areaRequired(role: string, username?: string) {
  if (role === 'constructor' || role === 'external') return true;
  if (role === 'admin' && username && username !== 'admin') return true;
  return false;
}

function openCreate() {
  Object.assign(createModel, {
    username: '',
    password: '',
    real_name: '',
    phone: '',
    role: 'inspector',
    status: 'approved',
    managed_area_id: undefined,
  });
  createOpen.value = true;
}

async function submitCreate() {
  if (saving.value) return;
  if (!createModel.username.trim() || !createModel.real_name.trim()) {
    message.warning('请填写账号和姓名');
    return;
  }
  if (!/^[\x20-\x7E]{6,}$/.test(createModel.password)) {
    message.warning('初始密码需不少于 6 位 ASCII 字符');
    return;
  }
  if (areaRequired(createModel.role, createModel.username.trim()) && !createModel.managed_area_id) {
    message.warning('请为该岗位选择负责区域');
    return;
  }
  saving.value = true;
  try {
    await createUser({
      username: createModel.username.trim(),
      password: createModel.password,
      real_name: createModel.real_name.trim(),
      phone: createModel.phone.trim() || null,
      role: createModel.role,
      status: createModel.status,
      managed_area_id: createModel.managed_area_id ?? null,
    });
    createOpen.value = false;
    message.success('用户已创建');
    await load();
  } catch {
    /* Errors are reported by requestClient */
  } finally {
    saving.value = false;
  }
}

function edit(person: Person) {
  editing.value = person;
  Object.assign(editModel, {
    real_name: person.real_name || '',
    phone: person.phone || '',
    role: person.role,
    status: person.status,
    managed_area_id: person.managed_area_id || undefined,
  });
}

async function save() {
  if (!editing.value || saving.value) return;
  if (areaRequired(editModel.role, editing.value.username) && !editModel.managed_area_id) {
    message.warning('请为该岗位选择负责区域');
    return;
  }
  saving.value = true;
  try {
    await requestClient.put(`/users/${editing.value.id}/permissions`, {
      real_name: editModel.real_name.trim(),
      phone: editModel.phone.trim(),
      role: editModel.role,
      status: editModel.status,
      managed_area_id: editModel.managed_area_id ?? null,
    });
    editing.value = undefined;
    message.success('授权已保存');
    await load();
  } catch {
    /* Error is shown by the request client. */
  } finally {
    saving.value = false;
  }
}

async function quickApprove(person: Person) {
  try {
    await requestClient.put(`/users/${person.id}/approve`);
    message.success(`已启用 ${person.real_name}`);
    await load();
  } catch {
    /* Error is shown by the request client. */
  }
}

async function quickStatus(person: Person, nextStatus: 'approved' | 'suspended') {
  try {
    await requestClient.put(`/users/${person.id}/permissions`, {
      role: person.role,
      status: nextStatus,
      managed_area_id: person.managed_area_id ?? null,
    });
    message.success(nextStatus === 'approved' ? `已启用 ${person.real_name}` : `已停用 ${person.real_name}`);
    await load();
  } catch {
    /* Error is shown by the request client. */
  }
}

function openResetPassword(person: Person) {
  resetTarget.value = person;
  resetModel.new_password = '';
  resetModel.confirm_password = '';
}

async function submitResetPassword() {
  if (!resetTarget.value || resetting.value) return;
  if (!/^[\x20-\x7E]{6,}$/.test(resetModel.new_password)) {
    message.warning('新密码需不少于 6 位 ASCII 字符');
    return;
  }
  if (resetModel.new_password !== resetModel.confirm_password) {
    message.warning('两次输入的新密码不一致');
    return;
  }
  resetting.value = true;
  try {
    await resetUserPassword(resetTarget.value.id, resetModel.new_password);
    message.success(`已重置 ${resetTarget.value.real_name} 的密码`);
    resetTarget.value = undefined;
  } catch {
    /* Error is shown by the request client. */
  } finally {
    resetting.value = false;
  }
}

function remove(person: Person) {
  Modal.confirm({
    title: `删除账号 ${person.real_name}（${person.username}）？`,
    content: '已启用或存在历史任务/票据/罚单记录的账号不可物理删除，请先停用。',
    okType: 'danger',
    onOk: async () => {
      await requestClient.delete(`/users/${person.id}`);
      message.success('账号已删除');
      await load();
    },
  });
}
</script>

<template>
  <Page title="用户与授权" description="超级管理员可直建账号、审批注册、配置项目经理/生产经理/安全员/施工员岗位及负责区域">
    <div class="grid gap-3">
      <!-- Role overview strip -->
      <Card size="small">
        <div class="flex flex-wrap items-center gap-2">
          <Tag
            class="cursor-pointer px-2.5 py-1 text-xs"
            :color="!roleFilter && !statusFilter ? 'processing' : 'default'"
            @click="roleFilter = ''; statusFilter = ''"
          >
            全部成员 {{ rows.length }}
          </Tag>
          <Tag
            class="cursor-pointer px-2.5 py-1 text-xs"
            :color="statusFilter === 'pending' ? 'orange' : pendingCount ? 'warning' : 'default'"
            @click="roleFilter = ''; statusFilter = statusFilter === 'pending' ? '' : 'pending'"
          >
            待审核 {{ pendingCount }}
          </Tag>
          <Tag
            v-for="item in roleStats"
            :key="item.value"
            class="cursor-pointer px-2.5 py-1 text-xs"
            :color="roleFilter === item.value ? roleColors[item.value] : 'default'"
            @click="roleFilter = roleFilter === item.value ? '' : item.value; statusFilter = ''"
          >
            {{ item.label }} {{ item.count }}
          </Tag>
        </div>
      </Card>

      <Card>
        <template #title>账号列表</template>
        <template #extra>
          <Space wrap>
            <Button :loading="loading" @click="load">
              <template #icon><RotateCw :size="14" /></template>
              刷新
            </Button>
            <Button type="primary" @click="openCreate">
              <template #icon><Plus :size="15" /></template>
              新增用户
            </Button>
          </Space>
        </template>

        <div class="mb-4 grid grid-cols-1 gap-2 sm:flex sm:flex-wrap sm:gap-3">
          <Input
            v-model:value="search"
            allow-clear
            class="sm:max-w-[18rem]"
            aria-label="搜索人员"
            placeholder="搜索姓名、账号或手机号"
          />
          <Select
            v-model:value="roleFilter"
            class="w-full sm:w-36"
            aria-label="岗位筛选"
            :options="[{ value: '', label: '全部岗位' }, ...roles]"
          />
          <Select
            v-model:value="statusFilter"
            class="w-full sm:w-32"
            aria-label="审核状态"
            :options="[{ value: '', label: '全部状态' }, ...statusOptions]"
          />
        </div>

        <Alert v-if="failed" class="mb-4" message="用户列表加载失败" type="error" />

        <ResponsiveTable :columns="columns" :data-source="list" :loading="loading" row-key="id" :scroll="{ x: 880 }" size="middle">
          <template #bodyCell="{ column, record }">
            <template v-if="column.key === 'phone'">{{ record.phone || '—' }}</template>
            <Tag v-if="column.key === 'role'" :color="roleColors[record.role] || 'default'">
              {{ roleLabels[record.role] || record.role }}
            </Tag>
            <template v-if="column.key === 'area'">{{ areaLabel(record as Person) }}</template>
            <Tag v-if="column.key === 'status'" :color="stateColors[record.status] || 'default'">
              {{ states[record.status] || record.status }}
            </Tag>
            <Space v-if="column.key === 'action'" wrap :size="4">
              <template v-if="String(record.id) !== users.userInfo?.userId">
                <Button v-if="record.status === 'pending'" size="small" type="link" @click="quickApprove(record as Person)">
                  通过
                </Button>
                <Button size="small" type="link" @click="edit(record as Person)">授权</Button>
                <Button size="small" type="link" @click="openResetPassword(record as Person)">
                  <template #icon><LockKeyhole :size="13" /></template>
                  改密
                </Button>
                <Button
                  v-if="record.status === 'approved'"
                  size="small"
                  type="link"
                  @click="quickStatus(record as Person, 'suspended')"
                >
                  停用
                </Button>
                <Button
                  v-else-if="record.status === 'suspended' || record.status === 'rejected'"
                  size="small"
                  type="link"
                  @click="quickStatus(record as Person, 'approved')"
                >
                  启用
                </Button>
                <Button v-if="record.status !== 'approved'" size="small" danger type="link" @click="remove(record as Person)">
                  删除
                </Button>
              </template>
              <Tag v-else color="blue">当前登录</Tag>
            </Space>
          </template>
        </ResponsiveTable>
      </Card>
    </div>

    <!-- 新增用户 -->
    <Modal v-model:open="createOpen" title="新增系统账号" :footer="null">
      <Form :model="createModel" layout="vertical" @finish="submitCreate">
        <div class="grid gap-x-3 sm:grid-cols-2">
          <FormItem name="username" label="登录账号" :rules="[{ required: true, message: '请输入登录账号' }]">
            <Input v-model:value="createModel.username" placeholder="如手机号或工号" :maxlength="50" />
          </FormItem>
          <FormItem name="real_name" label="姓名" :rules="[{ required: true, message: '请输入真实姓名' }]">
            <Input v-model:value="createModel.real_name" placeholder="真实姓名" :maxlength="50" />
          </FormItem>
        </div>
        <div class="grid gap-x-3 sm:grid-cols-2">
          <FormItem name="phone" label="手机号">
            <Input v-model:value="createModel.phone" placeholder="选填" :maxlength="20" />
          </FormItem>
          <FormItem name="password" label="初始密码（>=6位）" :rules="[{ required: true, message: '请输入初始密码' }]">
            <Input.Password v-model:value="createModel.password" placeholder="不少于 6 位 ASCII 字符" />
          </FormItem>
        </div>
        <div class="grid gap-x-3 sm:grid-cols-2">
          <FormItem name="role" label="岗位角色">
            <Select v-model:value="createModel.role" :options="roles" />
          </FormItem>
          <FormItem name="status" label="初始状态">
            <Select v-model:value="createModel.status" :options="statusOptions" />
          </FormItem>
        </div>
        <FormItem
          name="managed_area_id"
          :label="areaRequired(createModel.role, createModel.username) ? '负责区域（必选）' : '负责区域（留空则管辖全部活跃区域）'"
        >
          <Select v-model:value="createModel.managed_area_id" :options="allAreas" allow-clear placeholder="请选择区域" />
        </FormItem>
        <Alert v-if="roleHints[createModel.role]" class="mb-4" type="info" show-icon :message="roleHints[createModel.role]" />
        <div class="flex justify-end gap-2">
          <Button @click="createOpen = false">取消</Button>
          <Button type="primary" html-type="submit" :loading="saving">创建账号</Button>
        </div>
      </Form>
    </Modal>

    <!-- 账号授权编辑 -->
    <Modal :open="Boolean(editing)" :title="`账号授权 · ${editing?.real_name || ''}`" :footer="null" @cancel="editing = undefined">
      <Form :model="editModel" layout="vertical" @finish="save">
        <div class="grid gap-x-3 sm:grid-cols-2">
          <FormItem name="real_name" label="姓名" :rules="[{ required: true, message: '姓名不能为空' }]">
            <Input v-model:value="editModel.real_name" :maxlength="50" />
          </FormItem>
          <FormItem name="phone" label="手机号">
            <Input v-model:value="editModel.phone" :maxlength="20" />
          </FormItem>
        </div>
        <div class="grid gap-x-3 sm:grid-cols-2">
          <FormItem name="role" label="岗位">
            <Select v-model:value="editModel.role" :options="roles" />
          </FormItem>
          <FormItem name="status" label="账号状态">
            <Select v-model:value="editModel.status" :options="statusOptions" />
          </FormItem>
        </div>
        <FormItem
          name="managed_area_id"
          :label="areaRequired(editModel.role, editing?.username) ? '所属区域（必选）' : '所属区域（留空则覆盖全部活跃区域）'"
        >
          <Select v-model:value="editModel.managed_area_id" :options="allAreas" allow-clear placeholder="请选择区域" />
        </FormItem>
        <Alert v-if="roleHints[editModel.role]" class="mb-4" type="info" show-icon :message="roleHints[editModel.role]" />
        <div class="flex justify-end gap-2">
          <Button @click="editing = undefined">取消</Button>
          <Button type="primary" html-type="submit" :loading="saving">保存授权</Button>
        </div>
      </Form>
    </Modal>

    <!-- 重置密码 -->
    <Modal :open="Boolean(resetTarget)" :title="`重置密码 · ${resetTarget?.real_name || ''}`" :footer="null" @cancel="resetTarget = undefined">
      <Form :model="resetModel" layout="vertical" @finish="submitResetPassword">
        <FormItem name="new_password" label="新密码（不少于 6 位 ASCII 字符）" :rules="[{ required: true, message: '请输入新密码' }]">
          <Input.Password v-model:value="resetModel.new_password" />
        </FormItem>
        <FormItem name="confirm_password" label="确认新密码" :rules="[{ required: true, message: '请再次输入新密码' }]">
          <Input.Password v-model:value="resetModel.confirm_password" />
        </FormItem>
        <div class="flex justify-end gap-2">
          <Button @click="resetTarget = undefined">取消</Button>
          <Button type="primary" html-type="submit" :loading="resetting">确认重置</Button>
        </div>
      </Form>
    </Modal>
  </Page>
</template>
