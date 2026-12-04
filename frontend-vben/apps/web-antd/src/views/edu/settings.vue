<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue';
import { RouterLink, useRoute, useRouter } from 'vue-router';
import { message } from 'ant-design-vue';
import {
  Check,
  ChevronRight,
  ClipboardCheck,
  Download,
  LockKeyhole,
  Plus,
  RefreshCw,
  Search,
  Settings,
  ShieldCheck,
  Users,
  X,
} from '@vben/icons';
import { useUserStore } from '@vben/stores';
import { isSuperAdminRole } from '#/api/fieldwork';
import {
  EDU_ROLES,
  eduGet,
  eduPost,
  eduPut,
  fetchEduAreas,
  formatEduDate,
  triggerEduDownload,
  type EduAccount,
  type EduAreaContext,
  type EduAuditLog,
  type EduOrganization,
  type EduProject,
} from '#/api/edu';
import EduModal from './components/EduModal.vue';
import './edu-system.css';

type SettingsTab = 'project' | 'areas' | 'orgs' | 'accounts' | 'profile' | 'backup' | 'migration' | 'audit';

const route = useRoute();
const router = useRouter();
const userStore = useUserStore();

const isSuperAdmin = computed(() => isSuperAdminRole(userStore.userRoles));

const activeNav = ref<SettingsTab>('project');
const loading = ref(false);
const errorText = ref('');

const orgs = ref<EduOrganization[]>([]);
const project = ref<EduProject | null>(null);
const accounts = ref<EduAccount[]>([]);
const auditLogs = ref<EduAuditLog[]>([]);
const migrationReport = ref<Record<string, any> | null>(null);
const areaContext = ref<EduAreaContext | null>(null);
const assignAreaId = ref<number | undefined>();
const assignBusy = ref(false);

// Project form
const projectSaving = ref(false);
const projectForm = reactive({
  name: '',
  company: '',
  address: '',
  safety_contact: '',
  passing_score: 90,
  exam_minutes: 30,
  question_count: 20,
});

// Add Org modal
const orgModalOpen = ref(false);
const orgKind = ref<'company' | 'team'>('company');
const orgName = ref('');
const orgParentId = ref<number | undefined>();
const orgSaving = ref(false);

// Create Account modal
const accModalOpen = ref(false);
const accSaving = ref(false);
const accForm = reactive({
  name: '',
  username: '',
  password: '',
  role: 'safety' as 'safety' | 'foreman' | 'admin',
  team_id: undefined as number | undefined,
});

// Backup & Audit filter
const backupBusy = ref(false);
const auditSearch = ref('');

const companies = computed(() => orgs.value.filter((o) => o.kind === 'company'));
const teams = computed(() => orgs.value.filter((o) => o.kind === 'team'));
const companyNameById = computed(() => {
  const map: Record<number, string> = {};
  for (const c of companies.value) map[c.id] = c.name;
  return map;
});

const filteredAuditLogs = computed(() => {
  const kw = auditSearch.value.trim();
  if (!kw) return auditLogs.value;
  return auditLogs.value.filter(
    (l) => l.actor.includes(kw) || l.action.includes(kw) || l.message.includes(kw),
  );
});

const unassignedTotal = computed(() => {
  const c = areaContext.value?.unassigned_counts;
  return c ? (c.enrollments || 0) + (c.events || 0) + (c.archives || 0) : 0;
});

const navItems: { key: SettingsTab; label: string }[] = [
  { key: 'project', label: '项目信息与考试规则' },
  { key: 'areas', label: '区域信息与归属' },
  { key: 'orgs', label: '参建单位与班组' },
  { key: 'accounts', label: '教育账号与班组映射' },
  { key: 'profile', label: '超级管理员信息' },
  { key: 'backup', label: '加密数据备份' },
  { key: 'migration', label: '历史系统迁移报告' },
  { key: 'audit', label: '系统审计日志' },
];

function syncTabFromQuery() {
  const t = String(route.query.tab || '');
  if (navItems.some((item) => item.key === t)) {
    activeNav.value = t as SettingsTab;
  }
}

function selectNav(tab: SettingsTab) {
  activeNav.value = tab;
  void router.replace({ query: { ...route.query, tab } });
}

watch(() => route.query.tab, syncTabFromQuery, { immediate: true });

async function loadAll() {
  if (!isSuperAdmin.value) return;
  loading.value = true;
  errorText.value = '';
  try {
    const [orgList, proj, accs, logs, report, areaRes] = await Promise.all([
      eduGet<EduOrganization[]>('/organizations'),
      eduGet<EduProject>('/project'),
      eduGet<EduAccount[]>('/accounts'),
      eduGet<EduAuditLog[]>('/audit'),
      eduGet<Record<string, any> | null>('/migration-report'),
      fetchEduAreas(),
    ]);
    orgs.value = orgList;
    project.value = proj;
    Object.assign(projectForm, proj);
    accounts.value = accs;
    auditLogs.value = logs;
    migrationReport.value = report;
    areaContext.value = areaRes;
    if (!assignAreaId.value && areaRes.items.length > 0) {
      assignAreaId.value = areaRes.items[0]?.id;
    }
  } catch (err: any) {
    errorText.value = err?.message || '工作区设置数据加载失败';
  } finally {
    loading.value = false;
  }
}

onMounted(loadAll);

async function saveProject() {
  if (!isSuperAdmin.value) return;
  projectSaving.value = true;
  try {
    await eduPut('/project', projectForm);
    message.success('项目资料及后续考试规则已更新');
    await loadAll();
  } catch (err: any) {
    message.error(err?.message || '保存配置失败');
  } finally {
    projectSaving.value = false;
  }
}

function openCreateOrg(kind: 'company' | 'team') {
  orgKind.value = kind;
  orgName.value = '';
  orgParentId.value = undefined;
  orgModalOpen.value = true;
}

async function saveOrg() {
  if (orgName.value.trim().length < 2) {
    message.warning('组织名称至少 2 个字');
    return;
  }
  orgSaving.value = true;
  try {
    await eduPost('/organizations', {
      name: orgName.value.trim(),
      kind: orgKind.value,
      parent_id: orgKind.value === 'team' ? (orgParentId.value ?? null) : null,
    });
    orgModalOpen.value = false;
    message.success(orgKind.value === 'company' ? '参建单位已添加' : '作业班组已添加');
    await loadAll();
  } catch (err: any) {
    message.error(err?.message || '添加组织失败');
  } finally {
    orgSaving.value = false;
  }
}

function openCreateAccount() {
  accForm.name = '';
  accForm.username = '';
  accForm.password = '';
  accForm.role = 'safety';
  accForm.team_id = undefined;
  accModalOpen.value = true;
}

async function saveAccount() {
  if (!accForm.name.trim() || accForm.username.trim().length < 3 || accForm.password.length < 10) {
    message.warning('请填写姓名、至少3位账号及不少于10位的初始密码');
    return;
  }
  if (accForm.role === 'foreman' && !accForm.team_id) {
    message.warning('班组负责人必须关联对应班组');
    return;
  }
  accSaving.value = true;
  try {
    await eduPost('/accounts', {
      name: accForm.name.trim(),
      username: accForm.username.trim(),
      password: accForm.password,
      role: accForm.role,
      team_id: accForm.role === 'foreman' ? (accForm.team_id ?? null) : (accForm.team_id ?? null),
    });
    accModalOpen.value = false;
    message.success('管理账号已创建');
    await loadAll();
  } catch (err: any) {
    message.error(err?.message || '创建账号失败');
  } finally {
    accSaving.value = false;
  }
}

async function toggleAccountActive(acc: EduAccount) {
  try {
    const res = await eduPost<{ active: boolean }>(`/accounts/${acc.id}/toggle`);
    acc.active = res.active;
    message.success(res.active ? '账号已启用' : '账号已停用');
  } catch (err: any) {
    message.error(err?.message || '切换账号状态失败');
  }
}

async function bindAccountTeam(accountId: number, rawVal: string) {
  const teamId = rawVal ? Number(rawVal) : null;
  try {
    await eduPut(`/accounts/${accountId}/team`, { team_id: teamId });
    message.success('班组关联已更新');
    await loadAll();
  } catch (err: any) {
    message.error(err?.message || '更新班组绑定失败');
  }
}

async function createBackup() {
  backupBusy.value = true;
  try {
    const out = await eduPost<{ url: string; name: string }>('/backup');
    triggerEduDownload(out.url, out.name);
    message.success('完整加密备份 ZIP 已生成');
    await loadAll();
  } catch (err: any) {
    message.error(err?.message || '生成备份失败');
  } finally {
    backupBusy.value = false;
  }
}

async function assignUnassigned() {
  if (!assignAreaId.value) {
    message.warning('请先选择目标区域');
    return;
  }
  assignBusy.value = true;
  try {
    const res = await eduPost<{ area_name: string; enrollments: number; events: number; archives: number }>(
      '/areas/assign-unassigned',
      { area_id: assignAreaId.value },
    );
    message.success(
      `已将未分配历史数据归属至「${res.area_name}」（进场 ${res.enrollments} 条、培训 ${res.events} 场、归档 ${res.archives} 份）`,
    );
    await loadAll();
  } catch (err: any) {
    message.error(err?.message || '历史数据归属失败');
  } finally {
    assignBusy.value = false;
  }
}
</script>

<template>
  <div class="edu-scope">
    <div class="edu-page-shell">
      <header class="edu-page-head">
        <div>
          <span class="edu-eyebrow">WORKSPACE SETTINGS</span>
          <h1>工作区设置</h1>
          <p>项目基础参数、考试组卷规则、参建单位班组、账号权限与全量加密备份管理</p>
        </div>
        <div v-if="isSuperAdmin" class="edu-page-actions">
          <button type="button" class="edu-btn" :disabled="loading" @click="loadAll">
            <RefreshCw :size="14" :class="{ 'edu-spin': loading }" /> 刷新配置
          </button>
        </div>
      </header>

      <!-- Strict Super-Admin Gate -->
      <section v-if="!isSuperAdmin" class="edu-panel">
        <div class="edu-empty">
          <span class="edu-empty-icon"><LockKeyhole :size="26" /></span>
          <h3>系统设置仅超级管理员可见与修改</h3>
          <p>当前登录账号无超级管理员权限，无法访问或更改系统参数、组织架构、账号与备份配置。</p>
        </div>
      </section>

      <template v-else>
        <div v-if="errorText" class="edu-banner error">{{ errorText }}</div>

        <div class="edu-settings-layout">
          <nav class="edu-settings-nav" aria-label="设置分区导航">
            <button
              v-for="item in navItems"
              :key="item.key"
              type="button"
              :class="{ active: activeNav === item.key }"
              @click="selectNav(item.key)"
            >
              <span>{{ item.label }}</span>
              <ChevronRight :size="14" />
            </button>
          </nav>

          <div style="display: flex; flex-direction: column; gap: 18px; min-width: 0;">
            <!-- Panel 1: Project & Exam Rules -->
            <section v-if="activeNav === 'project'" class="edu-panel">
              <header class="edu-panel-head">
                <div>
                  <h2>项目资料与后续考试规则</h2>
                  <p>规则修改后仅对新开启考卷生效，已作答或已归档试卷保持原始及格线</p>
                </div>
              </header>
              <form class="edu-panel-body" @submit.prevent="saveProject">
                <div class="edu-form-grid">
                  <div class="edu-field span-2">
                    <div class="edu-field-control">
                      <input v-model="projectForm.name" required placeholder="输入工程项目全称" />
                      <label>项目工程名称 *</label>
                    </div>
                  </div>
                  <div class="edu-field">
                    <div class="edu-field-control">
                      <input v-model="projectForm.company" placeholder="总承包或建设单位名称" />
                      <label>主建 / 总包单位</label>
                    </div>
                  </div>
                  <div class="edu-field">
                    <div class="edu-field-control">
                      <input v-model="projectForm.safety_contact" placeholder="安全负责人及联系方式" />
                      <label>项目安全负责人</label>
                    </div>
                  </div>
                  <div class="edu-field span-2">
                    <div class="edu-field-control">
                      <input v-model="projectForm.address" placeholder="工地现场地址" />
                      <label>项目所在地</label>
                    </div>
                  </div>
                  <div class="edu-field">
                    <div class="edu-field-control">
                      <input v-model.number="projectForm.passing_score" type="number" min="1" max="100" required />
                      <label>考核合格分数线（分）</label>
                    </div>
                  </div>
                  <div class="edu-field">
                    <div class="edu-field-control">
                      <input v-model.number="projectForm.exam_minutes" type="number" min="1" max="180" required />
                      <label>单场考试限时（分钟）</label>
                    </div>
                  </div>
                  <div class="edu-field">
                    <div class="edu-field-control">
                      <input v-model.number="projectForm.question_count" type="number" min="1" max="200" required />
                      <label>随机抽题题量（题）</label>
                    </div>
                  </div>
                </div>
                <div class="edu-form-footer">
                  <button type="submit" class="edu-btn primary" :disabled="projectSaving">
                    <Check :size="14" /> {{ projectSaving ? '保存中…' : '保存项目与考试配置' }}
                  </button>
                </div>
              </form>
            </section>

            <!-- Panel: Host Areas Overview & Legacy Data Assignment -->
            <section v-else-if="activeNav === 'areas'" class="edu-panel">
              <header class="edu-panel-head">
                <div>
                  <h2>主系统区域配置与数据归属</h2>
                  <p>除超级管理员外，其他账号仅可查看与操作所属绑定区域的教育信息；区域层级与用户绑定在系统设置中维护</p>
                </div>
                <div style="display: flex; gap: 8px; flex-wrap: wrap;">
                  <RouterLink class="edu-btn sm" to="/areas">
                    <Settings :size="13" /> 管理项目与区域
                  </RouterLink>
                  <RouterLink class="edu-btn primary sm" to="/approvals">
                    <Users :size="13" /> 配置用户负责区域
                  </RouterLink>
                </div>
              </header>

              <div v-if="!(areaContext?.items?.length)" class="edu-empty" style="padding: 28px;">
                <span class="edu-empty-icon"><Settings :size="24" /></span>
                <h3>暂未配置活跃区域</h3>
                <p>请前往主系统“项目与区域”创建工地分区，并在“用户与授权”中为相关账号绑定负责区域。</p>
              </div>
              <div v-else>
                <div v-for="a in areaContext.items" :key="a.id" class="edu-settings-row" style="flex-wrap: wrap;">
                  <div style="flex: 1; min-width: 180px;">
                    <strong style="display: block; font-size: 13.5px;">{{ a.full_name }}</strong>
                    <span class="edu-muted edu-mono">区域 ID: {{ a.id }}</span>
                  </div>
                  <div style="display: flex; gap: 6px; flex-wrap: wrap;">
                    <span class="edu-badge green">在场 {{ a.people_count ?? 0 }} 人</span>
                    <span class="edu-badge blue">培训 {{ a.event_count ?? 0 }} 场</span>
                    <span class="edu-badge">归档 {{ a.archive_count ?? 0 }} 份</span>
                  </div>
                </div>
              </div>

              <div style="padding: 16px 20px; border-top: 1px solid var(--edu-line); background: var(--edu-surface-alt);">
                <div style="display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;">
                  <div>
                    <strong style="display: block; font-size: 13.5px;">历史未分配区域数据归属</strong>
                    <p class="edu-muted" style="margin: 4px 0 0;">
                      当前未分配区域：进场记录 {{ areaContext?.unassigned_counts?.enrollments ?? 0 }} 条 ·
                      现场培训 {{ areaContext?.unassigned_counts?.events ?? 0 }} 场 ·
                      导出归档 {{ areaContext?.unassigned_counts?.archives ?? 0 }} 份
                    </p>
                  </div>
                  <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
                    <select
                      class="edu-tool-select"
                      aria-label="选择目标归属区域"
                      :value="assignAreaId ?? ''"
                      @change="assignAreaId = ($event.target as HTMLSelectElement).value ? Number(($event.target as HTMLSelectElement).value) : undefined"
                    >
                      <option value="">请选择目标区域</option>
                      <option v-for="a in areaContext?.items || []" :key="a.id" :value="a.id">{{ a.full_name }}</option>
                    </select>
                    <button
                      type="button"
                      class="edu-btn primary sm"
                      :disabled="assignBusy || !assignAreaId || unassignedTotal === 0"
                      @click="assignUnassigned"
                    >
                      <Check :size="13" /> {{ assignBusy ? '归属中…' : '一键归属历史未分配数据' }}
                    </button>
                  </div>
                </div>
              </div>
            </section>

            <!-- Panel 2: Organizations (Companies & Teams) -->
            <section v-else-if="activeNav === 'orgs'" class="edu-panel">
              <header class="edu-panel-head">
                <div>
                  <h2>参建单位与作业班组</h2>
                  <p>共 {{ companies.length }} 家参建单位 · {{ teams.length }} 个作业班组</p>
                </div>
                <div style="display: flex; gap: 8px; flex-wrap: wrap;">
                  <button type="button" class="edu-btn sm" @click="openCreateOrg('company')">
                    <Plus :size="13" /> 新增参建单位
                  </button>
                  <button type="button" class="edu-btn primary sm" @click="openCreateOrg('team')">
                    <Plus :size="13" /> 新增作业班组
                  </button>
                </div>
              </header>
              <div v-if="!orgs.length" class="edu-empty">
                <span class="edu-empty-icon"><Users :size="24" /></span>
                <h3>暂未配置参建单位或班组</h3>
              </div>
              <div v-else>
                <div v-for="o in orgs" :key="o.id" class="edu-settings-row">
                  <span class="edu-roster-summary-icon" style="width: 36px; height: 36px;">
                    <Users :size="16" />
                  </span>
                  <div style="flex: 1; min-width: 0;">
                    <strong style="display: block; font-size: 13.5px;">{{ o.name }}</strong>
                    <span class="edu-muted">
                      {{ o.kind === 'company' ? '参建单位' : `作业班组 · 隶属 ${o.parent_id ? (companyNameById[o.parent_id] || '未指定单位') : '直属项目部'}` }}
                    </span>
                  </div>
                  <span :class="['edu-badge', o.kind === 'company' ? 'blue' : '']">
                    {{ o.kind === 'company' ? '单位' : '班组' }}
                  </span>
                </div>
              </div>
            </section>

            <!-- Panel 3: Edu Accounts & Team Binding -->
            <section v-else-if="activeNav === 'accounts'" class="edu-panel">
              <header class="edu-panel-head">
                <div>
                  <h2>安全教育管理账号与班组范围</h2>
                  <p>已同步宿主用户及独立班组负责人账号；班组长仅可查看所属班组人员档案</p>
                </div>
                <button type="button" class="edu-btn primary sm" @click="openCreateAccount">
                  <Plus :size="13" /> 新增独立账号
                </button>
              </header>
              <div v-if="!accounts.length" class="edu-empty"><p>暂无非工人账号</p></div>
              <div v-else>
                <div v-for="acc in accounts" :key="acc.id" class="edu-settings-row" style="flex-wrap: wrap;">
                  <div style="flex: 1; min-width: 200px;">
                    <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
                      <strong style="font-size: 13.5px;">{{ acc.name }}</strong>
                      <span class="edu-badge blue">{{ EDU_ROLES[acc.role] || acc.role }}</span>
                      <span :class="['edu-badge', acc.active ? 'green' : 'red']">
                        {{ acc.active ? '启用中' : '已停用' }}
                      </span>
                    </div>
                    <span class="edu-muted edu-mono">账号：{{ acc.username }}</span>
                  </div>
                  <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
                    <select
                      class="edu-tool-select"
                      :value="acc.team_id ?? ''"
                      aria-label="绑定班组"
                      @change="bindAccountTeam(acc.id, ($event.target as HTMLSelectElement).value)"
                    >
                      <option value="">全工地视野</option>
                      <option v-for="t in teams" :key="t.id" :value="t.id">绑定：{{ t.name }}</option>
                    </select>
                    <button
                      type="button"
                      :class="['edu-btn sm', acc.active ? 'danger-soft' : 'soft']"
                      @click="toggleAccountActive(acc)"
                    >
                      {{ acc.active ? '停用' : '启用' }}
                    </button>
                  </div>
                </div>
              </div>
            </section>

            <!-- Panel 4: Super Admin Profile Card -->
            <section v-else-if="activeNav === 'profile'" class="edu-panel">
              <header class="edu-panel-head">
                <div>
                  <h2>超级管理员身份与全局设置入口</h2>
                  <p>安全教育模块复用主系统单点认证；以下操作仅超管账号可执行</p>
                </div>
              </header>
              <div class="edu-panel-body" style="display: flex; flex-direction: column; gap: 16px;">
                <div class="edu-profile-grid">
                  <div class="edu-profile-kv">
                    <span>当前超管姓名</span>
                    <strong>{{ userStore.userInfo?.realName || '管理员' }}</strong>
                  </div>
                  <div class="edu-profile-kv">
                    <span>登录账号</span>
                    <strong class="edu-mono">{{ userStore.userInfo?.username || 'admin' }}</strong>
                  </div>
                  <div class="edu-profile-kv">
                    <span>当前项目</span>
                    <strong>{{ project?.name || '华庭建设项目' }}</strong>
                  </div>
                  <div class="edu-profile-kv">
                    <span>权限级别</span>
                    <strong><span class="edu-badge green">超级管理员</span></strong>
                  </div>
                </div>
                <div style="display: flex; gap: 10px; flex-wrap: wrap;">
                  <RouterLink class="edu-btn primary sm" to="/approvals">
                    <Users :size="14" /> 主系统用户与角色管理
                  </RouterLink>
                  <RouterLink class="edu-btn sm" to="/settings">
                    <Settings :size="14" /> 主系统外观与 AI 设置
                  </RouterLink>
                </div>
              </div>
            </section>

            <!-- Panel 5: Encrypted Backup -->
            <section v-else-if="activeNav === 'backup'" class="edu-panel">
              <header class="edu-panel-head">
                <div>
                  <h2>全量加密备份打包</h2>
                  <p>导出包含独立数据库 edu.db、Fernet 密钥 encryption.key 及全体图像/签字/视频附件</p>
                </div>
              </header>
              <div class="edu-panel-body">
                <div class="edu-banner" style="background: var(--edu-warning-bg); border-color: color-mix(in srgb, var(--edu-warning) 32%, transparent); color: var(--edu-warning);">
                  <ShieldCheck :size="18" />
                  <span>备份包内含加密密钥与个人证件原图，下载后请存储在离线或加密介质中。</span>
                </div>
                <button type="button" class="edu-btn primary" :disabled="backupBusy" @click="createBackup">
                  <Download :size="15" /> {{ backupBusy ? '正在打包加密备份…' : '立即生成并下载完整备份 (.zip)' }}
                </button>
              </div>
            </section>

            <!-- Panel 6: Legacy Migration Report -->
            <section v-else-if="activeNav === 'migration'" class="edu-panel">
              <header class="edu-panel-head">
                <div>
                  <h2>历史旧系统迁移核对报告</h2>
                  <p>展示由原旧版安全教育数据库迁移至当前系统的记录统计</p>
                </div>
              </header>
              <div class="edu-panel-body">
                <div v-if="!migrationReport" class="edu-empty" style="padding: 24px;">
                  <p>当前未检测到历史数据迁移报告文件</p>
                </div>
                <template v-else>
                  <div class="edu-migration-counts">
                    <span v-for="(val, key) in migrationReport" :key="key" class="edu-badge blue">
                      {{ key }}: {{ typeof val === 'object' ? JSON.stringify(val) : val }}
                    </span>
                  </div>
                  <pre style="margin: 12px 0 0; padding: 14px; border-radius: 10px; border: 1px solid var(--edu-line); background: var(--edu-surface-alt); font-size: 12px; overflow: auto;">{{ JSON.stringify(migrationReport, null, 2) }}</pre>
                </template>
              </div>
            </section>

            <!-- Panel 7: System Audit Logs -->
            <section v-else class="edu-panel">
              <header class="edu-panel-head">
                <div>
                  <h2>系统安全审计日志 ({{ filteredAuditLogs.length }})</h2>
                  <p>记录所有管理端敏感写入、导包及配置变更操作</p>
                </div>
                <label class="edu-search-field" style="flex: 0 1 260px;">
                  <Search :size="14" />
                  <input v-model="auditSearch" type="search" placeholder="过滤操作人、动作或详情…" />
                  <button v-if="auditSearch" type="button" class="edu-icon-btn" style="width: 24px; height: 24px; min-width: 24px; border: 0;" @click="auditSearch = ''">
                    <X :size="13" />
                  </button>
                </label>
              </header>
              <div v-if="!filteredAuditLogs.length" class="edu-empty">
                <span class="edu-empty-icon"><ClipboardCheck :size="24" /></span>
                <h3>暂无匹配审计日志</h3>
              </div>
              <div v-else>
                <div v-for="log in filteredAuditLogs" :key="log.id" class="edu-settings-row" style="justify-content: space-between; flex-wrap: wrap;">
                  <div>
                    <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
                      <strong style="font-size: 13px;">{{ log.actor }}</strong>
                      <span class="edu-badge blue edu-mono">{{ log.action }}</span>
                    </div>
                    <p style="margin: 4px 0 0; font-size: 12.5px;">{{ log.message }}</p>
                  </div>
                  <span class="edu-muted">{{ formatEduDate(log.created_at, true) }}</span>
                </div>
              </div>
            </section>
          </div>
        </div>

        <!-- Add Organization Modal -->
        <EduModal v-model:open="orgModalOpen" :title="orgKind === 'company' ? '新增参建单位' : '新增作业班组'" center-spring swipe-to-close :close-disabled="orgSaving">
          <form @submit.prevent="saveOrg">
            <div class="edu-field">
              <div class="edu-field-control">
                <input v-model="orgName" :placeholder="orgKind === 'company' ? '输入参建单位全称' : '输入作业班组名称'" required />
                <label>{{ orgKind === 'company' ? '单位名称 *' : '班组名称 *' }}</label>
              </div>
            </div>
            <div v-if="orgKind === 'team'" class="edu-field">
              <div class="edu-field-control label-raised">
                <select :value="orgParentId ?? ''" @change="orgParentId = ($event.target as HTMLSelectElement).value ? Number(($event.target as HTMLSelectElement).value) : undefined">
                  <option value="">直属项目部（暂不指定上级单位）</option>
                  <option v-for="c in companies" :key="c.id" :value="c.id">{{ c.name }}</option>
                </select>
                <label>隶属参建单位</label>
              </div>
            </div>
            <div class="edu-form-footer">
              <button type="button" class="edu-btn" @click="orgModalOpen = false">取消</button>
              <button type="submit" class="edu-btn primary" :disabled="orgSaving">{{ orgSaving ? '添加中…' : '确认添加' }}</button>
            </div>
          </form>
        </EduModal>

        <!-- Create Edu Account Modal -->
        <EduModal v-model:open="accModalOpen" title="新增教育模块管理账号" center-spring swipe-to-close :close-disabled="accSaving">
          <form @submit.prevent="saveAccount">
            <div class="edu-field">
              <div class="edu-field-control">
                <input v-model="accForm.name" placeholder="姓名或岗位称呼" required />
                <label>姓名 *</label>
              </div>
            </div>
            <div class="edu-field">
              <div class="edu-field-control">
                <input v-model="accForm.username" minlength="3" autocomplete="off" placeholder="至少 3 位字符" required />
                <label>登录账号 *</label>
              </div>
            </div>
            <div class="edu-field">
              <div class="edu-field-control">
                <input v-model="accForm.password" type="password" minlength="10" autocomplete="new-password" placeholder="至少 10 位安全密码" required />
                <label>初始密码（≥10位） *</label>
              </div>
            </div>
            <div class="edu-field">
              <div class="edu-field-control label-raised">
                <select v-model="accForm.role">
                  <option value="safety">安全员</option>
                  <option value="foreman">班组负责人</option>
                  <option value="admin">项目管理员</option>
                </select>
                <label>账号角色</label>
              </div>
            </div>
            <div v-if="accForm.role === 'foreman'" class="edu-field">
              <div class="edu-field-control label-raised">
                <select :value="accForm.team_id ?? ''" required @change="accForm.team_id = ($event.target as HTMLSelectElement).value ? Number(($event.target as HTMLSelectElement).value) : undefined">
                  <option value="">请选择负责班组</option>
                  <option v-for="t in teams" :key="t.id" :value="t.id">{{ t.name }}</option>
                </select>
                <label>关联作业班组 *</label>
              </div>
            </div>
            <div class="edu-form-footer">
              <button type="button" class="edu-btn" @click="accModalOpen = false">取消</button>
              <button type="submit" class="edu-btn primary" :disabled="accSaving">{{ accSaving ? '创建中…' : '创建账号' }}</button>
            </div>
          </form>
        </EduModal>
      </template>
    </div>
  </div>
</template>
