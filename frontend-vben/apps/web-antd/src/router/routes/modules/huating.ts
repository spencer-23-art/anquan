import type { RouteRecordRaw } from 'vue-router';

const staff = ['admin', 'project_manager', 'production_manager', 'inspector', 'constructor', 'external'];
const safety = ['admin', 'project_manager', 'production_manager', 'inspector', 'external'];
const dispatchers = ['admin', 'project_manager', 'production_manager'];
const managers = ['super_admin'];

const routes: RouteRecordRaw[] = [
  {
    name: 'DashboardGroup',
    path: '/workbench',
    meta: { title: '工作台', icon: 'lucide:layout-dashboard', order: 0, authority: staff, hideInBreadcrumb: false },
    children: [
      { name: 'Overview', path: '/overview', component: () => import('#/views/huating/overview.vue'),
        meta: { title: '工作概览', icon: 'lucide:chart-column', authority: dispatchers, affixTab: true } },
      { name: 'Tasks', path: '/dashboard', component: () => import('#/views/huating/tasks.vue'),
        meta: { title: '任务执行', icon: 'lucide:list-checks', authority: staff, fullPathKey: false } },
    ],
  },
  {
    name: 'FieldGroup',
    path: '/fieldwork',
    meta: { title: '现场管理', icon: 'lucide:hard-hat', order: 10, authority: safety },
    children: [
      { name: 'Risk', path: '/ai-chat', component: () => import('#/views/huating/analysis.vue'), props: { mode: 'safety' },
        meta: { title: '安全控制', icon: 'lucide:shield-check', authority: dispatchers } },
      { name: 'Quality', path: '/quality-control', component: () => import('#/views/huating/analysis.vue'), props: { mode: 'quality' },
        meta: { title: '质量控制', icon: 'lucide:clipboard-check', authority: dispatchers } },
      { name: 'Permits', path: '/permits', component: () => import('#/views/huating/permits.vue'),
        meta: { title: '作业许可', icon: 'lucide:file-check', authority: safety } },
      { name: 'Fines', path: '/fines', component: () => import('#/views/huating/fines.vue'),
        meta: { title: '在线罚单', icon: 'lucide:receipt-text', authority: safety } },
      { name: 'Logs', path: '/safety-logs', component: () => import('#/views/huating/logs.vue'),
        meta: { title: '安全日志', icon: 'lucide:calendar-days', authority: safety } },
    ],
  },
  {
    name: 'EduGroup',
    path: '/edu',
    meta: { title: '工人管理', icon: 'lucide:graduation-cap', order: 15, authority: staff },
    children: [
      {
        name: 'EduDashboard',
        path: '/edu/dashboard',
        component: () => import('#/views/edu/dashboard.vue'),
        meta: { title: '教育总览', icon: 'lucide:chart-column', authority: staff },
      },
      {
        name: 'EduPeople',
        path: '/edu/people',
        component: () => import('#/views/edu/people.vue'),
        meta: { title: '人员花名册', icon: 'lucide:users', authority: staff },
      },
      {
        name: 'EduTraining',
        path: '/edu/training',
        component: () => import('#/views/edu/training.vue'),
        meta: { title: '三级安全教育', icon: 'lucide:video', authority: staff },
      },
      {
        name: 'EduExams',
        path: '/edu/exams',
        component: () => import('#/views/edu/exams.vue'),
        meta: { title: '考试与题库', icon: 'lucide:clipboard-check', authority: staff },
      },
      {
        name: 'EduArchives',
        path: '/edu/archives',
        component: () => import('#/views/edu/archives.vue'),
        meta: { title: '档案与导出', icon: 'lucide:archive', authority: staff },
      },
      {
        name: 'EduSettings',
        path: '/edu/settings',
        component: () => import('#/views/edu/settings.vue'),
        meta: { title: '工作区设置', icon: 'lucide:sliders-horizontal', authority: managers },
      },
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
