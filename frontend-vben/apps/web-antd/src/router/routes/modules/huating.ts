import type { RouteRecordRaw } from 'vue-router';

const staff = ['admin', 'inspector', 'constructor', 'external'];
const safety = ['admin', 'inspector', 'external'];
const managers = ['admin'];

const routes: RouteRecordRaw[] = [
  {
    name: 'DashboardGroup',
    path: '/workbench',
    meta: { title: '工作台', icon: 'lucide:layout-dashboard', order: 0, authority: staff, hideInBreadcrumb: false },
    children: [
      { name: 'Overview', path: '/overview', component: () => import('#/views/huating/overview.vue'),
        meta: { title: '工作概览', icon: 'lucide:chart-column', authority: managers, affixTab: true } },
      { name: 'Tasks', path: '/dashboard', component: () => import('#/views/huating/tasks.vue'),
        meta: { title: '任务执行', icon: 'lucide:list-checks', authority: staff, fullPathKey: false } },
      { name: 'TaskNotifications', path: '/task-notifications', component: () => import('#/views/huating/task-notifications.vue'),
        meta: { title: '任务通知', icon: 'lucide:bell', authority: ['inspector', 'constructor'] } },
    ],
  },
  {
    name: 'FieldGroup',
    path: '/fieldwork',
    meta: { title: '现场管理', icon: 'lucide:hard-hat', order: 10, authority: safety },
    children: [
      { name: 'Risk', path: '/ai-chat', component: () => import('#/views/huating/analysis.vue'), props: { mode: 'safety' },
        meta: { title: '安全控制', icon: 'lucide:shield-check', authority: managers } },
      { name: 'Quality', path: '/quality-control', component: () => import('#/views/huating/analysis.vue'), props: { mode: 'quality' },
        meta: { title: '质量控制', icon: 'lucide:clipboard-check', authority: managers } },
      { name: 'Permits', path: '/permits', component: () => import('#/views/huating/permits.vue'),
        meta: { title: '作业许可', icon: 'lucide:file-check', authority: safety } },
      { name: 'Fines', path: '/fines', component: () => import('#/views/huating/fines.vue'),
        meta: { title: '在线罚单', icon: 'lucide:receipt-text', authority: safety } },
      { name: 'Logs', path: '/safety-logs', component: () => import('#/views/huating/logs.vue'),
        meta: { title: '安全日志', icon: 'lucide:calendar-days', authority: safety } },
    ],
  },
  {
    name: 'ManagementGroup',
    path: '/management',
    meta: { title: '系统管理', icon: 'lucide:settings', order: 20, authority: managers },
    children: [
      { name: 'Areas', path: '/areas', component: () => import('#/views/huating/areas.vue'),
        meta: { title: '项目与区域', icon: 'lucide:map', authority: managers } },
      { name: 'Users', path: '/approvals', component: () => import('#/views/huating/users.vue'),
        meta: { title: '用户与授权', icon: 'lucide:users', authority: managers } },
      { name: 'Settings', path: '/settings', component: () => import('#/views/huating/settings.vue'),
        meta: { title: '系统设置', icon: 'lucide:sliders-horizontal', authority: managers } },
    ],
  },
];

export default routes;
