<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { Page } from '@vben/common-ui';
import { useUserStore } from '@vben/stores';
import { Alert, Spin, message } from 'ant-design-vue';
import {
  ArrowUpToLine,
  ChevronDown,
  ClipboardCheck,
  RefreshCw,
  RotateCw,
  ShieldCheck,
  Users,
} from '@vben/icons';
import { canEditEdu, isSuperAdminRole } from '#/api/fieldwork';
import {
  eduAreaFilter,
  eduGet,
  fetchEduAreas,
  formatEduAreaScopeLabel,
  formatEduDate,
  setEduAreaFilter,
  syncEduAreaFilterWithContext,
  type EduAreaContext,
  type EduDashboard,
  type EduOrganization,
} from '#/api/edu';
import PersonFormModal from './components/PersonFormModal.vue';
import PersonDetailDrawer from './components/PersonDetailDrawer.vue';
import QrCodeModal from './components/QrCodeModal.vue';
import EduDashHoldCard from './components/EduDashHoldCard.vue';
import MobileCardHoldOverlay from './components/MobileCardHoldOverlay.vue';
import {
  DEFAULT_CARD_ORDER,
  useMobileCardHold,
  type HoldCardId,
  type HoldMenuItem,
} from './components/useMobileCardHold';

const router = useRouter();
const userStore = useUserStore();
const cardHold = useMobileCardHold();

const loading = ref(false);
const errorText = ref('');
const data = ref<EduDashboard | null>(null);
const organizations = ref<EduOrganization[]>([]);
const areaContext = ref<EduAreaContext | null>(null);

const quickEntryOpen = ref(false);
const detailOpen = ref(false);
const detailPersonId = ref<number | null>(null);

const qrOpen = ref(false);
const qrTitle = ref('');
const qrSubtitle = ref('');
const qrUrl = ref('');
const qrExpires = ref('');

const isSuperAdmin = computed(() => isSuperAdminRole(userStore.userRoles));
const canEdit = computed(() => canEditEdu(userStore.userRoles));

const areaOptions = computed(() => areaContext.value?.items || []);
const defaultAreaId = computed(
  () =>
    (eduAreaFilter.value > 0 ? eduAreaFilter.value : null) ??
    areaContext.value?.managed_area_id ??
    (areaOptions.value.length === 1 ? (areaOptions.value[0]?.id ?? null) : null),
);
const isUnboundNonAdmin = computed(() =>
  Boolean(areaContext.value && !areaContext.value.is_unrestricted && !areaContext.value.managed_area_id),
);
const showAreaSelect = computed(() =>
  Boolean(areaContext.value && (areaContext.value.is_unrestricted || areaOptions.value.length > 1)),
);
const areaScopeLabel = computed(() => formatEduAreaScopeLabel(areaContext.value, eduAreaFilter.value));

const percent = computed(() => {
  if (!data.value || !data.value.active) return 0;
  return Math.round((data.value.complete / data.value.active) * 100);
});

const maxTrend = computed(() => {
  if (!data.value?.trend?.length) return 2;
  return Math.max(2, ...data.value.trend.map((t) => t.count));
});

const stats = computed(() => {
  const d = data.value;
  if (!d) return [];
  return [
    {
      label: '当前在场人员',
      value: d.active,
      sub: `累计建档 ${d.total} 人`,
      share: d.total ? Math.min(d.active / d.total, 1) : 0,
      tone: 'teal',
      to: '/edu/people?status=active',
    },
    {
      label: '三级考核合格',
      value: Math.max(0, d.active - d.awaiting_exam),
      sub: '三级考核全部通过',
      tone: 'blue',
      to: '/edu/people?status=active&stage=passed',
    },
    {
      label: '待完成教育',
      value: d.awaiting_training,
      sub: '跟进实际培训进度',
      tone: 'amber',
      to: '/edu/people?status=active&stage=training',
    },
    {
      label: '证件临期提醒',
      value: d.expiring,
      sub: '已到期或 30 天内到期',
      tone: 'rose',
      to: '/edu/people?status=active&stage=expiring',
    },
  ];
});

const holdCardsLeft: HoldCardId[] = ['education', 'people', 'trend'];

function getHoldMenuItems(id: HoldCardId): HoldMenuItem[] {
  const order = cardHold.cardOrder.value;
  const isTop = order[0] === id;
  const isCustomOrder = order.some((c, idx) => c !== DEFAULT_CARD_ORDER[idx]);

  const commonOrder: HoldMenuItem[] = [
    ...(!isTop
      ? [
          {
            id: 'pin-top',
            label: '置顶此卡片',
            onSelect: () => {
              cardHold.promoteCardToTop(id);
              message.success('已移至首页卡片首位');
            },
          },
        ]
      : []),
    ...(isCustomOrder
      ? [
          {
            id: 'reset-order',
            label: '恢复默认排序',
            onSelect: () => {
              cardHold.resetCardOrder();
              message.success('已恢复默认卡片顺序');
            },
          },
        ]
      : []),
  ];

  if (id === 'people') {
    return [
      { id: 'open-people', label: '查看全部花名册', onSelect: () => void router.push('/edu/people') },
      ...(canEdit.value
        ? [{ id: 'quick-entry', label: '拍证快速录入', onSelect: () => { quickEntryOpen.value = true; } }]
        : []),
      ...commonOrder,
    ];
  }
  if (id === 'education') {
    return [
      { id: 'open-training', label: '进入教育中心', onSelect: () => void router.push('/edu/training') },
      ...(canEdit.value
        ? [{ id: 'new-training', label: '安排新培训', onSelect: () => void router.push('/edu/training?new=1') }]
        : []),
      ...commonOrder,
    ];
  }
  if (id === 'trend') {
    return [
      { id: 'open-active-people', label: '查看在场人员', onSelect: () => void router.push('/edu/people?status=active') },
      {
        id: 'refresh-trend',
        label: '刷新进场统计',
        onSelect: () => {
          void loadAll();
          message.success('统计数据已刷新');
        },
      },
      ...commonOrder,
    ];
  }
  return [
    ...(isSuperAdmin.value
      ? [{ id: 'open-companies', label: '管理参建单位', onSelect: () => void router.push('/edu/settings?tab=orgs') }]
      : []),
    {
      id: 'refresh-companies',
      label: '刷新单位分布',
      onSelect: () => {
        void loadAll();
        message.success('单位分布已更新');
      },
    },
    ...commonOrder,
  ];
}

const activeHoldItems = computed(() =>
  cardHold.lifted.value ? getHoldMenuItems(cardHold.lifted.value.id) : [],
);

async function loadAll() {
  loading.value = true;
  errorText.value = '';
  try {
    const areas = await fetchEduAreas();
    areaContext.value = areas;
    const activeArea = syncEduAreaFilterWithContext(areas);
    const qs = activeArea !== 0 ? `?area_id=${activeArea}` : '';
    const [dash, orgs] = await Promise.all([
      eduGet<EduDashboard>(`/dashboard${qs}`),
      eduGet<EduOrganization[]>('/organizations'),
    ]);
    data.value = dash;
    organizations.value = orgs;
  } catch (err: any) {
    errorText.value = err?.message || '加载教育总览失败';
  } finally {
    loading.value = false;
  }
}

onMounted(loadAll);

function openPerson(id: number) {
  detailPersonId.value = id;
  detailOpen.value = true;
}

function cardBindProps(id: HoldCardId) {
  return {
    floating: false,
    charging: cardHold.chargingId.value === id,
    lifted: cardHold.lifted.value?.id === id,
    cardStyle: cardHold.cardStyle(id),
  };
}
</script>

<template>
  <Page content-class="p-4 sm:p-6 md:p-7" :auto-content-height="false">
    <div class="edu-dash-shell">
      <!-- 页头：重新排版标题 + 下方内嵌区域选择胶囊 -->
      <header class="edu-page-header">
        <div class="edu-page-header-main">
          <span class="edu-eyebrow">PROJECT OVERVIEW</span>
          <h1>项目安全总览</h1>
          <div class="edu-header-meta">
            <label v-if="showAreaSelect" class="edu-area-scope-picker">
              <span class="edu-area-scope-prefix">区域：</span>
              <strong class="edu-area-scope-value">{{ areaScopeLabel }}</strong>
              <ChevronDown :size="14" class="edu-area-scope-caret" aria-hidden="true" />
              <select
                :value="eduAreaFilter"
                class="edu-area-scope-native"
                aria-label="按区域筛选"
                @change="(e) => { setEduAreaFilter(Number((e.target as HTMLSelectElement).value)); loadAll(); }"
              >
                <option :value="0">{{ areaContext?.is_unrestricted ? '全部区域' : `${areaContext?.managed_area_name || '本辖区'}（全部）` }}</option>
                <option v-if="areaContext?.is_unrestricted" :value="-1">未分配区域</option>
                <option v-for="a in areaOptions" :key="a.id" :value="a.id">{{ a.full_name }}</option>
              </select>
            </label>
            <span v-else-if="areaScopeLabel" class="edu-area-scope-pill">
              区域：<strong>{{ areaScopeLabel }}</strong>
            </span>
            <span v-if="!canEdit" class="edu-badge amber">只读查看模式</span>
          </div>
        </div>
        <div class="edu-page-actions">
          <div class="edu-dashboard-actions">
            <RouterLink class="edu-btn" to="/edu/training" aria-label="查看教育安排">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <path d="M21.42 10.922a1 1 0 0 0-.019-1.838L12.83 5.18a2 2 0 0 0-1.66 0L2.6 9.08a1 1 0 0 0 0 1.832l8.57 3.908a2 2 0 0 0 1.66 0z" />
                <path d="M22 10v6" />
                <path d="M6 12.5V16a6 3 0 0 0 12 0v-3.5" />
              </svg>
              <span>查看教育安排</span>
            </RouterLink>
            <RouterLink v-if="canEdit" class="edu-btn edu-btn-primary" to="/edu/people?new=1" aria-label="录入新人员">
              <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
                <circle cx="9" cy="7" r="4" />
                <line x1="19" x2="19" y1="8" y2="14" />
                <line x1="22" x2="16" y1="11" y2="11" />
              </svg>
              <span>录入新人员</span>
            </RouterLink>
          </div>
        </div>
      </header>

      <Alert
        v-if="isUnboundNonAdmin"
        type="warning"
        show-icon
        style="margin-bottom: 16px;"
        message="当前账号尚未绑定负责区域，仅可查看本人所属区域的三级教育信息。请联系超级管理员在“用户与授权 / 项目与区域”中绑定负责区域。"
      />

      <div v-if="loading && !data" class="flex h-64 items-center justify-center">
        <Spin size="large" />
      </div>
      <Alert v-else-if="errorText" type="error" show-icon :message="errorText">
        <template #action>
          <a class="text-primary text-xs" @click="loadAll">重试</a>
        </template>
      </Alert>

      <template v-else-if="data">
        <!-- KPI 4 指标卡 -->
        <div class="edu-stat-grid">
          <RouterLink
            v-for="s in stats"
            :key="s.label"
            class="edu-stat-card"
            :class="`stat-tone-${s.tone}`"
            :to="s.to"
          >
            <div class="edu-stat-top">{{ s.label }}</div>
            <div class="edu-stat-number">
              {{ s.value.toLocaleString() }}<span>人</span>
            </div>
            <div v-if="s.share !== undefined" class="edu-stat-share" aria-hidden="true">
              <span :style="{ inlineSize: `${s.share * 100}%` }" />
            </div>
            <div class="edu-stat-bottom">{{ s.sub }}</div>
          </RouterLink>
        </div>

        <!-- 主工作区命名网格 -->
        <div class="edu-dashboard-main">
          <div class="edu-dashboard-left">
            <EduDashHoldCard
              v-for="id in holdCardsLeft"
              :key="id"
              :ref="(el: any) => cardHold.setCardRef(id, el?.$el ?? el)"
              :card-id="id"
              :data="data"
              :percent="percent"
              :max-trend="maxTrend"
              v-bind="cardBindProps(id)"
              @pointerdown="(e: PointerEvent) => cardHold.onCardPointerDown(id, e)"
              @contextmenu="cardHold.onCardContextMenu"
              @click.capture="cardHold.onCardClickCapture"
              @open-person="openPerson"
            />
          </div>

          <aside class="edu-dashboard-right">
            <!-- 快捷工作入口 -->
            <section class="edu-dashboard-shortcuts">
              <div class="edu-shortcuts-head">
                <h2>快捷工作入口</h2>
              </div>
              <div class="edu-quick-grid">
                <button v-if="canEdit" type="button" aria-label="拍证录入" @click="quickEntryOpen = true">
                  <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                    <path d="M3 7V5a2 2 0 0 1 2-2h2" />
                    <path d="M17 3h2a2 2 0 0 1 2 2v2" />
                    <path d="M21 17v2a2 2 0 0 1-2 2h-2" />
                    <path d="M7 21H5a2 2 0 0 1-2-2v-2" />
                    <line x1="7" x2="17" y1="12" y2="12" />
                  </svg>
                  <span>拍证录入</span>
                  <small>快速建立档案</small>
                </button>
                <RouterLink v-else to="/edu/people">
                  <Users :size="18" />
                  <span>人员花名册</span>
                  <small>查阅本区人员</small>
                </RouterLink>
                <RouterLink v-if="canEdit" to="/edu/training?new=1">
                  <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                    <path d="M21.42 10.922a1 1 0 0 0-.019-1.838L12.83 5.18a2 2 0 0 0-1.66 0L2.6 9.08a1 1 0 0 0 0 1.832l8.57 3.908a2 2 0 0 0 1.66 0z" />
                    <path d="M22 10v6" />
                    <path d="M6 12.5V16a6 3 0 0 0 12 0v-3.5" />
                  </svg>
                  <span>安排培训</span>
                  <small>创建教育场次</small>
                </RouterLink>
                <RouterLink v-else to="/edu/training">
                  <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                    <path d="M21.42 10.922a1 1 0 0 0-.019-1.838L12.83 5.18a2 2 0 0 0-1.66 0L2.6 9.08a1 1 0 0 0 0 1.832l8.57 3.908a2 2 0 0 0 1.66 0z" />
                    <path d="M22 10v6" />
                    <path d="M6 12.5V16a6 3 0 0 0 12 0v-3.5" />
                  </svg>
                  <span>教育课程</span>
                  <small>查看课程安排</small>
                </RouterLink>
                <RouterLink to="/edu/exams">
                  <ClipboardCheck :size="18" />
                  <span>考试管理</span>
                  <small>{{ canEdit ? '考核与补考' : '成绩与题库' }}</small>
                </RouterLink>
                <RouterLink to="/edu/archives">
                  <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                    <path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z" />
                    <path d="M14 2v4a2 2 0 0 0 2 2h4" />
                    <path d="M12 18v-6" />
                    <path d="m9 15 3 3 3-3" />
                  </svg>
                  <span>{{ canEdit ? '导出资料' : '电子档案' }}</span>
                  <small>{{ canEdit ? '归档与打印' : '查看与下载' }}</small>
                </RouterLink>
              </div>
            </section>

            <EduDashHoldCard
              :ref="(el: any) => cardHold.setCardRef('companies', el?.$el ?? el)"
              card-id="companies"
              :data="data"
              :percent="percent"
              :max-trend="maxTrend"
              :can-manage-orgs="isSuperAdmin"
              v-bind="cardBindProps('companies')"
              @pointerdown="(e: PointerEvent) => cardHold.onCardPointerDown('companies', e)"
              @contextmenu="cardHold.onCardContextMenu"
              @click.capture="cardHold.onCardClickCapture"
            />

            <div class="edu-dashboard-footnote">
              <ShieldCheck :size="18" />
              <div>
                <strong>数据真实，记录清晰</strong>
                <p>学时、成绩与签字分别记录 · 资料随实际工作逐步完善</p>
              </div>
            </div>
          </aside>
        </div>

        <!-- 底栏 -->
        <div class="edu-page-bottom">
          <span>
            <span class="edu-online-dot" />
            数据更新于 {{ formatEduDate(data.updated_at, true) }}
          </span>
          <span>华庭建设三级培训系统 · 让安全管理井然有序</span>
        </div>
      </template>

      <!-- 弹层复用原逻辑 -->
      <PersonFormModal
        v-if="canEdit"
        v-model:open="quickEntryOpen"
        :organizations="organizations"
        :areas="areaOptions"
        :default-area-id="defaultAreaId"
        :auto-open-camera="true"
        @saved="loadAll"
        @open-existing="openPerson"
      />

      <PersonDetailDrawer
        v-model:open="detailOpen"
        :person-id="detailPersonId"
        :organizations="organizations"
        :areas="areaOptions"
        :default-area-id="defaultAreaId"
        :is-manager="canEdit"
        @changed="loadAll"
        @open-invite="
          (invite, name) => {
            qrTitle = `${name} · 工人教育与考试入口`;
            qrSubtitle = '请工人本人使用手机扫码观看视频、在线答题并签字（30 分钟有效）';
            qrUrl = invite.url;
            qrExpires = invite.expires_at;
            qrOpen = true;
          }
        "
      />

      <QrCodeModal
        v-model:open="qrOpen"
        :title="qrTitle"
        :subtitle="qrSubtitle"
        :url="qrUrl"
        :expires-at="qrExpires"
      />

      <MobileCardHoldOverlay
        :lifted="cardHold.lifted.value"
        :items="activeHoldItems"
        :can-dismiss-from-backdrop="cardHold.canDismissFromBackdrop"
        @dismiss="cardHold.dismiss"
        @set-menu-el="(el) => { cardHold.menuEl.value = el; }"
        @sync-items="(items) => { cardHold.currentMenuItems.value = items; }"
      >
        <template #default="{ id }">
          <EduDashHoldCard
            v-if="data"
            :card-id="id"
            :data="data"
            :percent="percent"
            :max-trend="maxTrend"
            :can-manage-orgs="isSuperAdmin"
            floating
          />
        </template>
        <template #icon="{ itemId }">
          <ArrowUpToLine v-if="itemId === 'pin-top'" :size="16" />
          <RotateCw v-else-if="itemId === 'reset-order'" :size="16" />
          <Users v-else-if="itemId === 'open-people' || itemId === 'open-active-people'" :size="16" />
          <ClipboardCheck v-else-if="itemId === 'new-training'" :size="16" />
          <RefreshCw v-else-if="itemId === 'refresh-trend' || itemId === 'refresh-companies'" :size="16" />
          <ShieldCheck v-else :size="16" />
        </template>
      </MobileCardHoldOverlay>
    </div>
  </Page>
</template>

<style scoped>
.edu-dash-shell {
  max-width: 1500px;
  margin: 0 auto;
  animation: edu-site-page 250ms cubic-bezier(0.16, 1, 0.3, 1) both;
}

/* 页头 */
.edu-page-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-end;
  gap: 16px;
  margin-bottom: 20px;
}

.edu-page-header-main {
  min-width: 0;
}

.edu-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.14em;
  color: hsl(var(--primary));
  margin-bottom: 5px;
}

.edu-eyebrow::before {
  content: '';
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: hsl(var(--primary));
  flex-shrink: 0;
}

.edu-page-header h1 {
  margin: 0;
  width: fit-content;
  max-width: 100%;
  font-size: clamp(24px, 2.4vw, 30px);
  font-weight: 700;
  letter-spacing: -0.025em;
  line-height: 1.18;
  color: hsl(var(--foreground));
}

.edu-header-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 9px;
}

.edu-area-scope-picker,
.edu-area-scope-pill {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 3px;
  min-height: 30px;
  padding: 0 11px;
  border-radius: 999px;
  background: color-mix(in srgb, hsl(var(--primary)) 11%, hsl(var(--card)));
  border: 1px solid color-mix(in srgb, hsl(var(--primary)) 26%, transparent);
  color: hsl(var(--primary));
  font-size: 12.5px;
  line-height: 1;
  max-width: 100%;
  transition: background-color 160ms ease, border-color 160ms ease;
}

.edu-area-scope-picker {
  cursor: pointer;
}

.edu-area-scope-picker:hover {
  background: color-mix(in srgb, hsl(var(--primary)) 16%, hsl(var(--card)));
  border-color: color-mix(in srgb, hsl(var(--primary)) 42%, transparent);
}

.edu-area-scope-picker:focus-within {
  outline: 2px solid color-mix(in srgb, hsl(var(--primary)) 45%, transparent);
  outline-offset: 2px;
}

.edu-area-scope-prefix {
  color: hsl(var(--primary));
  font-weight: 500;
  opacity: 0.85;
  white-space: nowrap;
}

.edu-area-scope-value {
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 220px;
}

.edu-area-scope-caret {
  flex-shrink: 0;
  color: hsl(var(--primary));
}

.edu-area-scope-native {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  opacity: 0;
  cursor: pointer;
  margin: 0;
  padding: 0;
  border: 0;
  font-size: 16px;
}

.edu-area-scope-pill strong {
  font-weight: 600;
}

.edu-dashboard-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.edu-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  min-height: 38px;
  padding: 0 16px;
  border-radius: 999px;
  border: 1px solid hsl(var(--border));
  background: hsl(var(--card));
  color: hsl(var(--foreground));
  font-size: 13.5px;
  font-weight: 600;
  text-decoration: none;
  cursor: pointer;
  white-space: nowrap;
  scale: 1;
  box-shadow: 0 4px 12px -6px rgb(15 23 42 / 14%);
  transition:
    scale 440ms linear(0, 0.52 20%, 1.24 48%, 0.94 72%, 1.03 88%, 1),
    background-color 180ms ease,
    border-color 180ms ease,
    box-shadow 260ms ease-out;
}

.edu-btn:hover {
  border-color: hsl(var(--primary) / 0.45);
  background: hsl(var(--accent));
}

.edu-btn:active {
  scale: 0.96;
  transition: scale 105ms cubic-bezier(0.2, 0.9, 0.3, 1);
}

.edu-btn-primary {
  background: hsl(var(--primary));
  color: hsl(var(--primary-foreground));
  border-color: transparent;
  box-shadow: 0 10px 24px -12px hsl(var(--primary) / 0.72);
}

.edu-btn-primary:hover {
  background: color-mix(in srgb, hsl(var(--primary)) 88%, white);
  border-color: transparent;
  color: hsl(var(--primary-foreground));
}

/* KPI 四卡 */
.edu-stat-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 18px;
}

.edu-stat-card {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-block-size: 150px;
  padding: 18px 20px;
  border: 1px solid hsl(var(--border));
  border-radius: 22px;
  background-color: hsl(var(--card));
  color: hsl(var(--foreground));
  text-decoration: none;
  box-shadow: 0 14px 32px -24px rgb(15 23 42 / 24%);
  scale: 1;
  animation: edu-linear-arrive 320ms cubic-bezier(0.16, 1, 0.3, 1) both;
  transition:
    scale 460ms linear(0, 0.52 20%, 1.24 48%, 0.94 72%, 1.03 88%, 1),
    transform 220ms cubic-bezier(0.16, 1, 0.3, 1),
    box-shadow 260ms ease-out,
    background-color 200ms ease,
    border-color 200ms ease;
}

.edu-stat-card:nth-child(2) {
  animation-delay: 30ms;
}
.edu-stat-card:nth-child(3) {
  animation-delay: 60ms;
}
.edu-stat-card:nth-child(4) {
  animation-delay: 90ms;
}

.edu-stat-card.stat-tone-teal {
  background-color: color-mix(in srgb, hsl(var(--primary)) 14%, hsl(var(--card)));
}
.edu-stat-card.stat-tone-blue {
  background-color: color-mix(in srgb, #3b82f6 13%, hsl(var(--card)));
}
.edu-stat-card.stat-tone-amber {
  background-color: color-mix(in srgb, #f59e0b 14%, hsl(var(--card)));
}
.edu-stat-card.stat-tone-rose {
  background-color: color-mix(in srgb, #f43f5e 13%, hsl(var(--card)));
}

.edu-stat-card:hover {
  transform: translateY(-2px);
  border-color: hsl(var(--primary) / 0.42);
  box-shadow: 0 18px 36px -22px rgb(15 23 42 / 30%);
}

.edu-stat-card:active {
  scale: 0.96;
  box-shadow: inset 0 4px 12px rgb(15 23 42 / 14%);
  transition: scale 105ms cubic-bezier(0.2, 0.9, 0.3, 1);
}

.edu-stat-top {
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1.4;
  color: hsl(var(--foreground));
}

.edu-stat-number {
  font-size: 26px;
  line-height: 1.1;
  letter-spacing: -0.025em;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  color: hsl(var(--foreground));
  margin: 0;
}

.edu-stat-number > span {
  font-size: 11px;
  font-weight: 400;
  color: hsl(var(--muted-foreground));
  margin-inline-start: 5px;
}

.edu-stat-share {
  block-size: 8px;
  margin-block: 4px 0;
  border-radius: 4px;
  background: hsl(var(--foreground) / 0.1);
  overflow: hidden;
}

.edu-stat-share > span {
  display: block;
  block-size: 100%;
  border-radius: inherit;
  background: hsl(var(--primary));
}

.edu-stat-bottom {
  margin-top: auto;
  font-size: 12px;
  line-height: 1.4;
  color: hsl(var(--muted-foreground));
}

/* 主工作区命名网格 */
.edu-dashboard-main {
  display: grid;
  grid-template-columns: minmax(0, 1.5fr) minmax(300px, 1fr);
  gap: 16px;
  align-items: start;
  grid-template-areas:
    'shortcuts shortcuts'
    'education people'
    'trend companies'
    'note note';
}

.edu-dashboard-left,
.edu-dashboard-right {
  display: contents;
}

/* 快捷工作入口 */
.edu-dashboard-shortcuts {
  grid-area: shortcuts;
  display: flex;
  align-items: center;
  padding: 6px 0;
  gap: 20px;
}

.edu-shortcuts-head {
  flex: 0 0 auto;
}

.edu-shortcuts-head h2 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: hsl(var(--foreground));
}

.edu-quick-grid {
  flex: 1;
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}

.edu-quick-grid > :is(a, button) {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 48px;
  padding: 12px 10px;
  border-radius: 12px;
  border: 1px solid hsl(var(--border));
  background: hsl(var(--card));
  color: hsl(var(--foreground));
  font: inherit;
  text-decoration: none;
  cursor: pointer;
  scale: 1;
  box-shadow: 0 8px 20px -16px rgb(15 23 42 / 20%);
  transition:
    scale 460ms linear(0, 0.52 20%, 1.24 48%, 0.94 72%, 1.03 88%, 1),
    background-color 180ms ease,
    border-color 180ms ease,
    box-shadow 220ms ease-out;
}

.edu-quick-grid > :is(a, button):hover {
  background: hsl(var(--accent));
  border-color: hsl(var(--primary) / 0.4);
}

.edu-quick-grid > :is(a, button):hover > svg {
  color: hsl(var(--primary));
  transform: translateY(-1px);
}

.edu-quick-grid > :is(a, button):active {
  scale: 0.96;
  background: hsl(var(--primary) / 0.1);
  box-shadow: inset 0 3px 10px rgb(15 23 42 / 14%);
  transition: scale 105ms cubic-bezier(0.2, 0.9, 0.3, 1);
}

.edu-quick-grid svg {
  color: hsl(var(--primary));
  flex-shrink: 0;
  transition: transform 180ms cubic-bezier(0.16, 1, 0.3, 1);
}

.edu-quick-grid span {
  font-size: 12.5px;
  font-weight: 500;
}

.edu-quick-grid small {
  display: none;
}

/* 底部说明条 */
.edu-dashboard-footnote {
  grid-area: note;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 16px;
  border-radius: 14px;
  border: 1px solid hsl(var(--border));
  background: hsl(var(--card) / 0.72);
  color: hsl(var(--muted-foreground));
  scale: 1;
  transition:
    scale 460ms linear(0, 0.52 20%, 1.24 48%, 0.94 72%, 1.03 88%, 1),
    box-shadow 200ms ease;
}

.edu-dashboard-footnote:active {
  scale: 0.96;
  transition: scale 105ms cubic-bezier(0.2, 0.9, 0.3, 1);
}

.edu-dashboard-footnote > svg {
  color: hsl(var(--primary));
  flex-shrink: 0;
}

.edu-dashboard-footnote strong {
  display: block;
  font-size: 12px;
  font-weight: 600;
  color: hsl(var(--foreground));
}

.edu-dashboard-footnote p {
  margin: 2px 0 0;
  font-size: 11px;
  color: hsl(var(--muted-foreground));
}

/* 底栏 */
.edu-page-bottom {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  font-size: 11px;
  color: hsl(var(--muted-foreground));
  margin-top: 22px;
}

.edu-page-bottom > span:first-child {
  display: inline-flex;
  align-items: center;
  gap: 7px;
}

.edu-online-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: hsl(var(--primary));
  box-shadow: 0 0 0 3px hsl(var(--primary) / 0.2);
}

@keyframes edu-site-page {
  from {
    opacity: 0.85;
    transform: translateY(5px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

@keyframes edu-linear-arrive {
  from {
    opacity: 0;
    translate: 0 5px;
  }
  to {
    opacity: 1;
    translate: 0 0;
  }
}

@media (max-width: 767px) {
  .edu-page-header {
    flex-direction: row;
    align-items: flex-start;
    flex-wrap: nowrap;
    margin-bottom: 16px;
  }

  .edu-page-header-main {
    flex: 1;
    min-width: 0;
  }

  .edu-page-header h1 {
    font-size: 22px;
  }

  .edu-area-scope-value {
    max-width: min(170px, 46vw);
  }

  .edu-page-actions {
    flex-shrink: 0;
  }

  .edu-dashboard-actions {
    gap: 7px;
  }

  .edu-dashboard-actions > .edu-btn {
    width: 40px;
    min-width: 40px;
    min-height: 44px;
    padding: 0;
  }

  .edu-dashboard-actions > .edu-btn > span {
    display: none;
  }

  .edu-stat-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px;
  }

  .edu-stat-card {
    min-block-size: 110px;
    padding: 14px;
  }

  .edu-stat-number {
    font-size: 22px;
  }

  .edu-dashboard-main {
    display: flex;
    flex-direction: column;
    gap: 14px;
    align-items: stretch;
  }

  .edu-dashboard-shortcuts {
    order: 0;
    display: block;
    padding: 1px 0;
  }

  .edu-shortcuts-head {
    display: none;
  }

  .edu-quick-grid {
    padding: 2px 0 4px;
    gap: 8px;
  }

  .edu-quick-grid > :is(a, button) {
    flex-direction: column;
    gap: 6px;
    min-height: 44px;
    padding: 11px 4px;
  }

  .edu-quick-grid svg {
    width: 21px;
    height: 21px;
  }

  .edu-quick-grid span {
    font-size: 11px;
  }

  .edu-dashboard-footnote {
    order: 10;
  }

  .edu-page-bottom {
    font-size: 10px;
    margin-top: 16px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .edu-dash-shell,
  .edu-stat-card {
    animation: none !important;
  }

  .edu-btn,
  .edu-stat-card,
  .edu-quick-grid > :is(a, button),
  .edu-dashboard-footnote {
    transition-duration: 140ms;
  }
}
</style>
