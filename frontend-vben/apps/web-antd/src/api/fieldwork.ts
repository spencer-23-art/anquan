import { requestClient } from './request';

export interface Area {
  id: number; name: string; parent_id?: number | null; description?: string; is_active: boolean;
}
export interface Person {
  id: number; real_name: string; username: string; role: string; status: string;
  managed_area_id?: number | null; phone?: string | null; created_at?: string;
}
export interface CreateUserPayload {
  username: string;
  password: string;
  real_name: string;
  phone?: string | null;
  role: string;
  managed_area_id?: number | null;
  status?: string;
}
export interface CheckItem {
  id?: number; risk_description: string; severity: string; status?: string;
  source?: 'manual';
  inspection_points?: string; photo_requirements?: string; measure?: string;
  photo_url?: string; checked_at?: string; note?: string;
}
export interface Permit {
  id: number; type: string; area_id: number; applicant_id: number; responsible_person: string;
  area?: Area; applicant?: Person; photo_url?: string; description?: string; end_time?: string; status: string;
}
export interface RequiredPermit {
  type: string; description?: string; reason?: string; photo_url?: string; uploaded_at?: string;
  covered_by_existing_permit?: boolean; existing_permit_match?: { remaining_percent: number };
}
export interface Task {
  id: number; title: string; kind: string; status: string; created_at: string; completed_at?: string;
  assignee_id: number; assignee?: Person; project_name?: string; area?: Area; work_point?: string; process_name?: string;
  checklist_items: CheckItem[]; required_permits?: RequiredPermit[]; associated_permits?: Permit[];
}

export const getAreas = (includeAll = false) =>
  requestClient.get<Area[]>('/areas', { params: { include_all: includeAll } });

export const getTaskList = () => requestClient.get<Task[]>('/tasks');
export const getUsers = (statusFilter?: string) =>
  requestClient.get<Person[]>('/users', { params: statusFilter ? { status_filter: statusFilter } : undefined });
export const createUser = (payload: CreateUserPayload) => requestClient.post<Person>('/users', payload);
export const resetUserPassword = (userId: number, newPassword: string) =>
  requestClient.put<{ message: string }>(`/users/${userId}/reset-password`, { new_password: newPassword });

export const DISPATCHER_ROLES = ['admin', 'project_manager', 'production_manager'] as const;
export const isDispatcherRole = (roles?: string[]) =>
  Boolean(roles?.some((r) => DISPATCHER_ROLES.includes(r as (typeof DISPATCHER_ROLES)[number])));
export const EDU_EDITOR_ROLES = ['admin', 'project_manager', 'inspector'] as const;
export const canEditEdu = (roles?: string[]) =>
  Boolean(roles?.some((r) => EDU_EDITOR_ROLES.includes(r as (typeof EDU_EDITOR_ROLES)[number])));
export const isSuperAdminRole = (roles?: string[]) => Boolean(roles?.includes('super_admin'));

export const roleLabels: Record<string, string> = {
  admin: '超级管理员',
  project_manager: '项目经理',
  production_manager: '生产经理',
  inspector: '安全员',
  constructor: '施工员',
  external: '其他单位',
};

export const roleColors: Record<string, string> = {
  admin: 'red',
  project_manager: 'purple',
  production_manager: 'blue',
  inspector: 'cyan',
  constructor: 'green',
  external: 'default',
};

export const taskStatus: Record<string, { text: string; color: string }> = {
  pending: { text: '待执行', color: 'orange' },
  in_progress: { text: '执行中', color: 'blue' },
  completed: { text: '已完成', color: 'green' },
};

export const permitLabels: Record<string, string> = {
  hot_work_level1: '一级动火作业票', hot_work_level2: '二级动火作业票', hot_work_level3: '普通动火作业票',
  height_level1: '一级高处作业票', height_level2: '二级高处作业票',
  height_level3: '三级高处作业票', height_special: '特级高处作业票',
  confined_space: '受限空间作业票', lifting: '吊装作业票', excavation: '动土作业票',
  electrical: '临时用电作业票', other: '其他作业票',
};

export function areaOptions(areas: Area[], includeInactive = false) {
  const byId = new Map(areas.map((area) => [area.id, area]));
  return areas.filter((area) => includeInactive || area.is_active).map((area) => ({
    value: area.id,
    label: [area.parent_id ? byId.get(area.parent_id)?.name : '', area.name].filter(Boolean).join(' / '),
  }));
}

export function protectedPhotoPaths(value?: string) {
  return [...new Set((value || '').split(',').map((part) => part.trim()).filter((path) => /^\/?uploads\//.test(path)))]
    .map((path) => '/files/' + path.replace(/^\/?uploads\//, '').split('/').map(encodeURIComponent).join('/'));
}

export const dateTime = (value?: string) =>
  value ? new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false }) : '—';
export const today = () => new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai' }).format(new Date());

export function download(data: Blob, filename: string) {
  const url = URL.createObjectURL(data);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function formData(values: Record<string, unknown>) {
  const body = new FormData();
  Object.entries(values).forEach(([key, value]) => {
    if (value != null) body.append(key, value instanceof Blob ? value : String(value));
  });
  return body;
}
