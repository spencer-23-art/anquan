<script setup lang="ts">
import { computed, type CSSProperties } from 'vue';
import { ChevronRight } from '@vben/icons';
import { eduAssetUrl, type EduDashboard, type EduProgress } from '#/api/edu';
import type { HoldCardId } from './useMobileCardHold';

const props = defineProps<{
  cardId: HoldCardId;
  data: EduDashboard;
  percent: number;
  maxTrend: number;
  canManageOrgs?: boolean;
  floating?: boolean;
  charging?: boolean;
  lifted?: boolean;
  cardStyle?: CSSProperties;
}>();

const emit = defineEmits<{
  (e: 'openPerson', id: number): void;
}>();

const LEVEL_NAMES = ['公司级教育', '项目级教育', '班组级教育'] as const;

const areaClass = computed(() => `edu-card-${props.cardId}`);

function levelPct(value: number) {
  const active = props.data.active;
  if (!active) return '0%';
  return `${Math.min(100, Math.round((value / active) * 1000) / 10)}%`;
}

function dotClass(p: EduProgress) {
  if (p.completed) return 'done';
  if (p.passed) return 'passed';
  if (p.educated) return 'educated';
  return '';
}

function barHeight(count: number) {
  const ratio = props.maxTrend ? (count / props.maxTrend) * 100 : 0;
  return `${Math.max(2, ratio)}%`;
}
</script>

<template>
  <section
    class="edu-panel edu-card-hold-target"
    :class="[areaClass, { 'is-floating': floating }]"
    :style="cardStyle"
    :data-card-id="cardId"
    :data-card-charging="charging ? 'true' : undefined"
    :data-card-lifted="lifted ? 'true' : undefined"
  >
    <!-- 1. 三级教育进度 -->
    <template v-if="cardId === 'education'">
      <header class="edu-panel-head">
        <div>
          <h2>三级教育进度</h2>
          <p>按本次进场统计 · 历史迁移成绩单独保留</p>
        </div>
        <RouterLink v-if="!floating" class="edu-text-link" to="/edu/training">教育中心</RouterLink>
        <span v-else class="edu-text-link">教育中心</span>
      </header>
      <div class="edu-education-overview">
        <div class="edu-completion-ring" :style="{ '--progress': `${percent}%` }">
          <div>
            <strong>{{ percent }}<small>%</small></strong>
            <span>资料完整率</span>
          </div>
        </div>
        <div class="edu-level-bars">
          <div
            v-for="(lv, idx) in data.levels"
            :key="lv.level"
            class="edu-level-bar-row"
            :data-level="lv.level"
          >
            <div class="edu-level-bar-label">
              <span class="edu-level-number">0{{ lv.level }}</span>
              <strong>{{ LEVEL_NAMES[idx] || `第${lv.level}级教育` }}</strong>
              <span>
                {{ lv.completed }}<small> / {{ data.active }} 人归档</small>
              </span>
            </div>
            <div class="edu-level-track" aria-hidden="true">
              <i :style="{ width: levelPct(lv.educated) }" />
              <b :style="{ width: levelPct(lv.passed) }" />
              <em :style="{ width: levelPct(lv.completed) }" />
            </div>
            <div class="edu-level-note">
              培训完成 {{ lv.educated }} 人 · 考核合格 {{ lv.passed }} 人
            </div>
          </div>
        </div>
      </div>
      <div class="edu-panel-legend">
        <span><i class="legend-light" />已培训</span>
        <span><i class="legend-mid" />考核合格</span>
        <span><i class="legend-dark" />签字确认并归档</span>
      </div>
    </template>

    <!-- 2. 近期人员动态 -->
    <template v-else-if="cardId === 'people'">
      <header class="edu-panel-head">
        <div>
          <h2>近期人员动态</h2>
          <p>最新建立的人员档案</p>
        </div>
        <RouterLink v-if="!floating" class="edu-text-link" to="/edu/people">全部花名册</RouterLink>
        <span v-else class="edu-text-link">全部花名册</span>
      </header>
      <div v-if="data.recent_people.length" class="edu-recent-people">
        <button
          v-for="p in data.recent_people"
          :key="p.id"
          type="button"
          class="edu-recent-person"
          @click="!floating && emit('openPerson', p.id)"
        >
          <span class="edu-avatar">
            <img
              v-if="p.photo_id"
              :src="eduAssetUrl(p.photo_id, { thumbnail: 96 })"
              :alt="p.name"
            />
            <span v-else>{{ p.name.slice(-1) }}</span>
          </span>
          <div class="edu-person-name">
            <strong>{{ p.name }}</strong>
            <span>{{ p.company || '未分单位' }} · {{ p.job || '工友' }}</span>
          </div>
          <div class="edu-level-dots" aria-label="三级教育进度">
            <span
              v-for="lv in [1, 2, 3]"
              :key="lv"
              :class="dotClass((p.progress || []).find((x) => x.level === lv) || ({} as EduProgress))"
            >
              {{ lv }}
            </span>
          </div>
          <span class="edu-badge" :class="p.review_status === 'approved' ? 'tone-green' : 'tone-amber'">
            {{ p.review_status === 'approved' ? '已审核' : '待审核' }}
          </span>
          <ChevronRight :size="16" class="edu-chevron" />
        </button>
      </div>
      <div v-else class="edu-empty-box">
        <strong>等待第一位工友加入</strong>
        <p>拍摄身份证或导入已有花名册，即可建立人员档案。</p>
        <RouterLink v-if="!floating" class="edu-btn-inline" to="/edu/people?new=1">开始录入</RouterLink>
      </div>
    </template>

    <!-- 3. 近 14 天进场记录 -->
    <template v-else-if="cardId === 'trend'">
      <header class="edu-panel-head">
        <div>
          <h2>近 14 天进场记录</h2>
          <p>包含再次进场，每次登记独立计数</p>
        </div>
        <span class="edu-muted-unit">单位 / 人</span>
      </header>
      <div
        class="edu-trend-chart"
        role="img"
        :aria-label="`近14天每日进场人数：${data.trend.map((t) => `${t.date} ${t.count}人`).join('；')}`"
      >
        <div class="edu-chart-axis">
          <span>{{ maxTrend }}</span>
          <span>{{ Math.round(maxTrend / 2) }}</span>
          <span>0</span>
        </div>
        <div class="edu-chart-bars">
          <div v-for="(t, i) in data.trend" :key="t.date" class="edu-chart-column">
            <span v-if="t.count" class="edu-chart-value">{{ t.count }}</span>
            <div
              class="edu-chart-bar"
              :class="{ today: i === data.trend.length - 1 }"
              :style="{ height: barHeight(t.count) }"
            />
            <small>{{ i % 3 === 0 || i === data.trend.length - 1 ? t.date.slice(5).replace('-', '/') : '' }}</small>
          </div>
        </div>
      </div>
    </template>

    <!-- 4. 参建单位 -->
    <template v-else-if="cardId === 'companies'">
      <header class="edu-panel-head">
        <div>
          <h2>参建单位</h2>
          <p>当前在场人员分布</p>
        </div>
        <RouterLink v-if="!floating && canManageOrgs" class="edu-text-link" to="/edu/settings?tab=orgs">管理</RouterLink>
        <span v-else-if="floating && canManageOrgs" class="edu-text-link">管理</span>
      </header>
      <div v-if="data.companies.length" class="edu-company-list">
        <div v-for="(c, i) in data.companies.slice(0, 5)" :key="c.name" class="edu-company-row">
          <span class="edu-company-mark">{{ String(i + 1).padStart(2, '0') }}</span>
          <strong>{{ c.name }}</strong>
          <span class="edu-company-count">{{ c.count }}<small> 人</small></span>
        </div>
      </div>
      <div v-else class="edu-small-empty">录入人员后显示单位分布</div>
    </template>
  </section>
</template>

<style scoped>
.edu-panel {
  background: hsl(var(--card));
  border: 1px solid hsl(var(--border));
  border-radius: 22px;
  box-shadow: 0 12px 30px -22px rgb(15 23 42 / 22%);
  overflow: hidden;
  min-width: 0;
  color: hsl(var(--foreground));
  scale: 1;
  transition:
    scale 460ms linear(0, 0.52 20%, 1.24 48%, 0.94 72%, 1.03 88%, 1),
    transform 220ms cubic-bezier(0.16, 1, 0.3, 1),
    box-shadow 260ms ease-out,
    border-color 200ms ease,
    background-color 200ms ease;
}

.edu-panel:not(.is-floating):not(:has(:is(a, button):active)):active {
  scale: 0.96;
  box-shadow: inset 0 4px 12px rgb(15 23 42 / 14%);
  transition:
    scale 105ms cubic-bezier(0.2, 0.9, 0.3, 1),
    box-shadow 105ms ease-out;
}

.edu-card-education {
  grid-area: education;
  background: color-mix(in srgb, hsl(var(--muted)) 38%, hsl(var(--card)));
}
.edu-card-people {
  grid-area: people;
}
.edu-card-trend {
  grid-area: trend;
}
.edu-card-companies {
  grid-area: companies;
}

.edu-card-hold-target[data-card-charging='true'] {
  scale: 0.97;
  transform: none;
  transition: scale 280ms cubic-bezier(0.22, 0.9, 0.3, 1);
  user-select: none;
  -webkit-user-select: none;
  -webkit-touch-callout: none;
}

.edu-card-hold-target[data-card-lifted='true'] {
  visibility: hidden;
  pointer-events: none;
}

.edu-panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 17px 20px;
}

.edu-panel-head h2 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  letter-spacing: 0.1px;
  color: hsl(var(--foreground));
}

.edu-panel-head p {
  margin: 3px 0 0;
  font-size: 10.5px;
  color: hsl(var(--muted-foreground));
}

.edu-text-link {
  font-size: 12px;
  font-weight: 500;
  color: hsl(var(--primary));
  text-decoration: none;
  white-space: nowrap;
}
.edu-text-link:hover {
  opacity: 0.82;
}

.edu-muted-unit {
  font-size: 11px;
  color: hsl(var(--muted-foreground));
  white-space: nowrap;
}

/* 三级教育进度 */
.edu-education-overview {
  display: flex;
  align-items: center;
  gap: 24px;
  padding: 6px 22px 20px;
}

.edu-completion-ring {
  width: 112px;
  height: 112px;
  flex-shrink: 0;
  border-radius: 50%;
  background: conic-gradient(hsl(var(--primary)) var(--progress, 0%), hsl(var(--border)) 0);
  display: grid;
  place-items: center;
  position: relative;
}

.edu-completion-ring::before {
  content: '';
  position: absolute;
  inset: 6px;
  border-radius: 50%;
  background: color-mix(in srgb, hsl(var(--muted)) 38%, hsl(var(--card)));
}

.edu-completion-ring > div {
  position: relative;
  text-align: center;
}

.edu-completion-ring strong {
  font-size: 28px;
  font-weight: 600;
  line-height: 1.05;
  letter-spacing: -0.02em;
  font-variant-numeric: tabular-nums;
  color: hsl(var(--foreground));
}

.edu-completion-ring small {
  font-size: 13px;
  margin-left: 2px;
}

.edu-completion-ring span {
  display: block;
  font-size: 10px;
  color: hsl(var(--muted-foreground));
  margin-top: 4px;
}

.edu-level-bars {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.edu-level-bar-row[data-level='1'] {
  --level-tone: #d97706;
}
.edu-level-bar-row[data-level='2'] {
  --level-tone: #2563eb;
}
.edu-level-bar-row[data-level='3'] {
  --level-tone: hsl(var(--primary));
}

.edu-level-bar-label {
  display: flex;
  align-items: center;
  gap: 7px;
  margin-bottom: 6px;
  font-size: 12px;
}

.edu-level-number {
  font-size: 10px;
  font-variant-numeric: tabular-nums;
  color: hsl(var(--muted-foreground));
}

.edu-level-bar-label strong {
  font-weight: 500;
  color: hsl(var(--foreground));
}

.edu-level-bar-label > span:last-child {
  margin-left: auto;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  color: hsl(var(--foreground));
}

.edu-level-bar-label small {
  font-size: 10px;
  color: hsl(var(--muted-foreground));
}

.edu-level-track {
  position: relative;
  height: 8px;
  border-radius: 4px;
  background: hsl(var(--muted));
  overflow: hidden;
}

.edu-level-track > :is(i, b, em) {
  position: absolute;
  left: 0;
  top: 0;
  height: 100%;
  display: block;
  border-radius: 4px;
  background: var(--level-tone, hsl(var(--primary)));
  transform-origin: left center;
  animation: edu-site-progress 600ms cubic-bezier(0.16, 1, 0.3, 1) both;
}

.edu-level-bar-row:nth-child(2) .edu-level-track > * {
  animation-delay: 45ms;
}
.edu-level-bar-row:nth-child(3) .edu-level-track > * {
  animation-delay: 90ms;
}

.edu-level-track > i {
  opacity: 0.28;
}
.edu-level-track > b {
  opacity: 0.58;
}
.edu-level-track > em {
  opacity: 1;
}

.edu-level-note {
  font-size: 10.5px;
  margin-top: 5px;
  color: hsl(var(--muted-foreground));
}

.edu-panel-legend {
  border-top: 1px solid hsl(var(--border));
  display: flex;
  justify-content: flex-end;
  gap: 16px;
  padding: 10px 20px;
  font-size: 10px;
  color: hsl(var(--muted-foreground));
}

.edu-panel-legend > span {
  display: flex;
  align-items: center;
  gap: 5px;
}

.edu-panel-legend i {
  width: 7px;
  height: 7px;
  border-radius: 2px;
  background: hsl(var(--primary));
}
.edu-panel-legend i.legend-light {
  opacity: 0.28;
}
.edu-panel-legend i.legend-mid {
  opacity: 0.58;
}
.edu-panel-legend i.legend-dark {
  opacity: 1;
}

/* 近期人员动态 */
.edu-recent-people {
  padding: 0 18px 6px;
}

.edu-recent-person {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 10px 4px;
  border: 0;
  border-bottom: 1px solid hsl(var(--border));
  background: transparent;
  color: inherit;
  text-align: left;
  cursor: pointer;
  scale: 1;
  transition:
    scale 460ms linear(0, 0.52 20%, 1.24 48%, 0.94 72%, 1.03 88%, 1),
    background-color 160ms ease,
    border-radius 160ms ease;
}

.edu-recent-person:last-child {
  border-bottom: 0;
}

.edu-recent-person:hover {
  background: hsl(var(--accent) / 0.55);
  border-radius: 10px;
}

.edu-recent-person:active {
  scale: 0.96;
  border-radius: 12px;
  transition: scale 105ms cubic-bezier(0.2, 0.9, 0.3, 1);
}

.edu-avatar {
  display: grid;
  place-items: center;
  width: 31px;
  height: 35px;
  background: hsl(var(--muted));
  border: 1px solid hsl(var(--border));
  border-radius: 7px;
  color: hsl(var(--foreground));
  font-size: 11px;
  font-weight: 600;
  overflow: hidden;
  flex-shrink: 0;
}

.edu-avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.edu-person-name {
  flex: 1;
  min-width: 0;
}

.edu-person-name strong {
  display: block;
  font-size: 13px;
  font-weight: 600;
  color: hsl(var(--foreground));
}

.edu-person-name span {
  display: block;
  font-size: 11px;
  color: hsl(var(--muted-foreground));
  margin-top: 2px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.edu-level-dots {
  display: flex;
  gap: 4px;
  flex-shrink: 0;
}

.edu-level-dots > span {
  display: grid;
  place-items: center;
  width: 18px;
  height: 19px;
  background: hsl(var(--muted));
  color: hsl(var(--muted-foreground));
  border: 1px solid hsl(var(--border));
  border-radius: 4px;
  font-size: 9px;
  font-weight: 600;
}

.edu-level-dots > span.educated,
.edu-level-dots > span.passed {
  color: hsl(var(--primary));
  background: hsl(var(--primary) / 0.14);
  border-color: hsl(var(--primary) / 0.35);
}

.edu-level-dots > span.done {
  background: hsl(var(--primary));
  color: hsl(var(--primary-foreground));
  border-color: hsl(var(--primary));
}

.edu-badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 7px;
  border-radius: 999px;
  font-size: 10px;
  font-weight: 500;
  white-space: nowrap;
}
.edu-badge.tone-green {
  background: rgb(16 185 129 / 14%);
  color: #059669;
}
.edu-badge.tone-amber {
  background: rgb(245 158 11 / 16%);
  color: #d97706;
}

.edu-chevron {
  color: hsl(var(--muted-foreground));
  flex-shrink: 0;
}

/* 14 天进场趋势 */
.edu-trend-chart {
  height: 194px;
  padding: 9px 20px 24px;
  display: flex;
}

.edu-chart-axis {
  width: 26px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  font-size: 10px;
  font-variant-numeric: tabular-nums;
  color: hsl(var(--muted-foreground));
  padding-bottom: 18px;
}

.edu-chart-bars {
  display: flex;
  flex: 1;
  align-items: flex-end;
  gap: 8px;
  border-bottom: 1px solid hsl(var(--border));
  position: relative;
  height: calc(100% - 18px);
  background-image: repeating-linear-gradient(
    to top,
    hsl(var(--border)) 0 1px,
    transparent 1px 49%
  );
}

.edu-chart-column {
  position: relative;
  flex: 1;
  height: 100%;
  display: flex;
  align-items: flex-end;
  justify-content: center;
}

.edu-chart-bar {
  width: 92%;
  min-width: 5px;
  border-radius: 7px 7px 3px 3px;
  background: color-mix(in srgb, hsl(var(--primary)) 32%, transparent);
  transform-origin: center bottom;
  animation: edu-site-chart 520ms cubic-bezier(0.16, 1, 0.3, 1) both;
  transition: background-color 160ms ease;
}

.edu-chart-column:hover .edu-chart-bar {
  background: color-mix(in srgb, hsl(var(--primary)) 58%, transparent);
}

.edu-chart-bar.today {
  background: hsl(var(--primary));
}

.edu-chart-column > small {
  position: absolute;
  bottom: -20px;
  font-size: 9px;
  font-variant-numeric: tabular-nums;
  color: hsl(var(--muted-foreground));
  white-space: nowrap;
}

.edu-chart-value {
  position: absolute;
  top: -15px;
  font-size: 9px;
  font-weight: 600;
  color: hsl(var(--primary));
  opacity: 0;
  transition: opacity 150ms ease;
}

.edu-chart-column:hover .edu-chart-value {
  opacity: 1;
}

/* 参建单位 */
.edu-company-list {
  padding: 0 20px 10px;
}

.edu-company-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 0;
  border-bottom: 1px solid hsl(var(--border));
}

.edu-company-row:last-child {
  border-bottom: 0;
}

.edu-company-mark {
  font-size: 11px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  color: hsl(var(--muted-foreground));
  width: 22px;
}

.edu-company-row strong {
  font-size: 13px;
  font-weight: 500;
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: hsl(var(--foreground));
}

.edu-company-count {
  font-size: 13px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  color: hsl(var(--primary));
}

.edu-company-count small {
  font-size: 10px;
  font-weight: 400;
  color: hsl(var(--muted-foreground));
}

.edu-small-empty,
.edu-empty-box {
  padding: 20px 20px 26px;
  text-align: center;
  color: hsl(var(--muted-foreground));
  font-size: 12px;
}

.edu-empty-box strong {
  display: block;
  font-size: 14px;
  color: hsl(var(--foreground));
  margin-bottom: 4px;
}

.edu-btn-inline {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  margin-top: 10px;
  padding: 7px 16px;
  border-radius: 999px;
  background: hsl(var(--primary));
  color: hsl(var(--primary-foreground));
  font-size: 12px;
  font-weight: 600;
  text-decoration: none;
}

@keyframes edu-site-progress {
  from {
    transform: scaleX(0.15);
  }
  to {
    transform: scaleX(1);
  }
}

@keyframes edu-site-chart {
  from {
    transform: scaleY(0.35);
  }
  to {
    transform: scaleY(1);
  }
}

@media (max-width: 767px) {
  .edu-card-hold-target {
    grid-area: auto !important;
    order: var(--mobile-order, 1);
    transition: transform 280ms cubic-bezier(0.22, 0.9, 0.36, 1);
    -webkit-touch-callout: none;
  }

  .edu-panel-head {
    padding: 16px;
  }

  .edu-education-overview {
    gap: 16px;
    padding: 4px 16px 17px;
  }

  .edu-completion-ring {
    width: 90px;
    height: 90px;
  }

  .edu-completion-ring::before {
    inset: 4px;
  }

  .edu-completion-ring strong {
    font-size: 24px;
  }

  .edu-completion-ring span {
    font-size: 9px;
  }

  .edu-level-bar-label {
    font-size: 11px;
    gap: 5px;
    margin-bottom: 6px;
  }

  .edu-panel-legend {
    gap: 12px;
    font-size: 9px;
    padding: 9px 16px;
  }

  .edu-trend-chart {
    height: 180px;
    padding-inline: 15px;
  }

  .edu-recent-person .edu-badge {
    display: none;
  }
}

@media (max-width: 360px) {
  .edu-education-overview {
    gap: 12px;
    padding-inline: 13px;
  }
  .edu-completion-ring {
    width: 76px;
    height: 76px;
  }
  .edu-completion-ring strong {
    font-size: 21px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .edu-panel,
  .edu-recent-person,
  .edu-level-track > :is(i, b, em),
  .edu-chart-bar {
    animation: none !important;
    transition-duration: 140ms;
  }
}
</style>
