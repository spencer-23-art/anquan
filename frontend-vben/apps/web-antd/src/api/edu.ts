import { ref } from 'vue';
import { useAccessStore } from '@vben/stores';

export const EDU_LEVELS = ['公司级教育', '项目级教育', '班组级教育'] as const;

export const EDU_ROLES: Record<string, string> = {
  admin: '管理员',
  safety: '安全员',
  foreman: '班组负责人',
  worker: '现场工人',
};

export const JOB_TYPES = [
  '普工',
  '木工',
  '泥工',
  '钢筋工',
  '电焊工',
  '电工',
  '安拆工',
  '塔吊司机',
  '吊车司机',
  '信号工',
  '电梯司机',
  '管理人员',
  '安全员',
];

export const EDUCATION_OPTIONS = ['小学', '初中', '高中', '中专', '大专', '本科', '其他'];

export interface EduUser {
  id: number;
  name: string;
  username: string;
  role: 'admin' | 'safety' | 'viewer' | 'foreman' | 'worker';
  person_id?: number | null;
  team_id?: number | null;
  csrf: string;
  project?: EduProject;
  host_role?: string;
  can_edit?: boolean;
  is_super_admin?: boolean;
  managed_area_id?: number | null;
  managed_area_name?: string;
  allowed_area_ids?: number[] | null;
}

export interface EduProject {
  id: number;
  name: string;
  company: string;
  address: string;
  safety_contact: string;
  passing_score: number;
  exam_minutes: number;
  question_count: number;
}

export interface EduOrganization {
  id: number;
  name: string;
  kind: 'company' | 'team';
  parent_id: number | null;
}

export interface EduProgress {
  level: number;
  label: string;
  educated: boolean;
  video_course_id?: number | null;
  video_completed?: boolean;
  video_required?: boolean;
  minutes: number;
  passed: boolean;
  score: number | null;
  signed: boolean;
  confirmed: boolean;
  unlocked: boolean;
  can_exam: boolean;
  completed: boolean;
  signature_id: number | null;
  signature_asset: string | null;
}

export interface EduPerson {
  id: number;
  code: string;
  name: string;
  id_masked: string;
  id_card?: string;
  nation: string;
  gender: string;
  age: number | null;
  birth_date: string;
  phone: string;
  address?: string;
  education: string;
  region: string;
  remark: string;
  emergency_contact?: string;
  emergency_phone?: string;
  review_status: 'approved' | 'pending' | 'rejected';
  photo_id: string | null;
  id_asset_id: string | null;
  medical_asset_id?: string | null;
  medical_asset_mime?: string | null;
  medical_asset_name?: string | null;
  company: string;
  company_id: number | null;
  team: string;
  team_id: number | null;
  area_id?: number | null;
  area_name?: string;
  job: string;
  enrollment_id: number;
  status: 'active' | 'exited' | 'inactive';
  entered_at: string;
  created_at: string;
  progress: EduProgress[];
  complete: boolean;
  passed_levels: number;
  source: string;
}

export interface EduCertificate {
  id: number;
  name: string;
  number: string;
  expires_on: string;
  asset_id: string | null;
  asset_mime?: string;
}

export interface EduEducationRecord {
  id: number;
  enrollment_id: number;
  title: string;
  level: number;
  minutes: number;
  method: string;
  completed_at: string;
}

export interface EduPersonDetail extends EduPerson {
  enrollments: {
    id: number;
    status: string;
    job: string;
    area_id?: number | null;
    area_name?: string;
    entered_at: string;
    exited_at: string | null;
    source: string;
  }[];
  certificates: EduCertificate[];
  education_history: EduEducationRecord[];
  exams: {
    id: string;
    enrollment_id: number;
    level: number;
    score: number | null;
    passed: boolean;
    status: string;
    submitted_at: string | null;
  }[];
  legacy_exams: {
    id: number;
    level: number;
    score: number;
    occurred_at: string;
    company: string;
    legacy: boolean;
  }[];
  medical_report?: {
    id: string;
    name: string;
    mime: string;
    size: number;
  } | null;
  files: {
    id: string;
    name: string;
    kind: string;
    mime: string;
    size: number;
  }[];
}

export interface EduCourse {
  id: number;
  title: string;
  level: number;
  content: string;
  minutes: number;
  video_id: string | null;
  published: boolean;
  revision: number;
}

export interface EduLevelVideoItem {
  level: number;
  course: EduCourse | null;
}

export interface EduAttendee {
  enrollment_id: number;
  person_id: number;
  name: string;
  checked_in_at: string | null;
  completed_at: string | null;
}

export interface EduEvent {
  id: number;
  title: string;
  level: number;
  trainer: string;
  location: string;
  starts_at: string;
  minutes: number;
  content: string;
  status: 'scheduled' | 'completed';
  area_id?: number | null;
  area_name?: string;
  attendees: EduAttendee[];
  proof_ids: string[];
}

export interface EduQuestion {
  id: number;
  level: number;
  kind: 'single' | 'multiple' | 'judge' | 'blank' | string;
  prompt: string;
  options: string[];
  answer: string;
  explanation?: string;
  active?: boolean;
  source?: string;
  user_answer?: string;
  correct?: boolean;
}

export interface EduAttempt {
  id: string;
  enrollment_id: number;
  level: number;
  status: 'active' | 'submitted';
  started_at: string;
  expires_at: string;
  submitted_at: string | null;
  server_now: string;
  questions: Omit<EduQuestion, 'answer' | 'explanation'>[];
  answers: Record<string, string>;
  paper_version: string;
  current_index: number;
  save_revision: number;
  score: number | null;
  passed: boolean;
  passing_score: number;
  details?: EduQuestion[];
}

export interface EduExamResult {
  id: string;
  person_id: number | null;
  name: string;
  level: number;
  score: number | null;
  passed: boolean | null;
  status: string;
  submitted_at: string | null;
  legacy: boolean;
  area_id?: number | null;
  area_name?: string;
}

export interface EduLegacyDetail {
  id?: number;
  name?: string;
  score?: number;
  details?: {
    id: number;
    question: string;
    correct_answer: string;
    user_answer: string;
    is_correct: boolean;
  }[];
}

export interface EduDashboard {
  active: number;
  total: number;
  today_added: number;
  pending: number;
  awaiting_training: number;
  awaiting_exam: number;
  awaiting_signature: number;
  complete: number;
  expiring: number;
  trend: { date: string; count: number }[];
  levels: {
    level: number;
    educated: number;
    passed: number;
    confirmed: number;
    completed: number;
  }[];
  companies: { name: string; count: number; complete: number }[];
  recent_people: EduPerson[];
  logs: { id: number; message: string; action: string; created_at: string }[];
  legacy_exams: number;
  area_scope?: EduAreaScope;
  updated_at: string;
}

export interface EduAreaOption {
  id: number;
  name: string;
  parent_id: number | null;
  full_name: string;
  is_active: boolean;
  people_count?: number;
  event_count?: number;
  archive_count?: number;
}

export interface EduAreaScope {
  managed_area_id: number | null;
  managed_area_name: string;
  is_unrestricted: boolean;
  can_edit: boolean;
  selected_area_id?: number | null;
}

export interface EduAreaContext {
  items: EduAreaOption[];
  managed_area_id: number | null;
  managed_area_name: string;
  is_unrestricted: boolean;
  can_edit: boolean;
  unassigned_counts?: {
    enrollments: number;
    events: number;
    archives: number;
    invitations?: number;
    assets?: number;
  };
}

export interface EduArchive {
  id: number;
  name: string;
  asset_id: string;
  kind: string;
  area_id?: number | null;
  area_name?: string;
  created_at: string;
}

export interface EduAuditLog {
  id: number;
  actor: string;
  action: string;
  entity: string;
  message: string;
  created_at: string;
}

export interface EduAccount {
  id: number;
  username: string;
  name: string;
  role: string;
  team_id: number | null;
  active: boolean;
}

export interface EduInvite {
  token: string;
  kind: 'register' | 'worker' | 'checkin';
  url: string;
  expires_at: string;
}

export interface EduInviteContext {
  kind: 'register' | 'worker' | 'checkin';
  project: string;
  team: string;
  team_id: number | null;
  company_id: number | null;
  expires_at: string;
}

export interface EduOcrResult {
  name: string;
  id_card: string;
  nation: string;
  address: string;
  asset_id?: string;
  id_valid?: boolean;
  needs_review?: boolean;
}

export interface EduCertOcrResult {
  name: string;
  number: string;
  expires_on: string;
  text: string;
  asset_id?: string;
  needs_review?: boolean;
}

export interface EduStudy {
  id: number;
  active_seconds: number;
  required_seconds: number;
  completed: boolean;
}

export interface EduUploadProgress {
  loaded: number;
  total: number;
  percent: number;
}

export interface EduPersonOption {
  id: number;
  name: string;
  review_status: string;
  enrollment_id: number;
  job: string;
  company: string;
  team: string;
  area_id?: number | null;
  area_name?: string;
  status: string;
}

export interface EduPeoplePage {
  items: EduPerson[];
  total: number;
  page: number;
  limit: number;
}

export interface EduImportPreview {
  id: string;
  rows: { row: number; name: string; id_masked: string; error: string }[];
  valid: number;
  total: number;
}

export class EduApiError extends Error {
  status: number;
  personId?: number;
  constructor(message: string, status = 400, personId?: number) {
    super(message);
    this.status = status;
    this.personId = personId;
  }
}

export function eduBasePrefix(): string {
  return import.meta.env.BASE_URL.replace(/\/$/, '');
}

export const EDU_API_BASE = eduBasePrefix() + '/api/edu';

let workerCsrf = '';

export function setWorkerCsrf(token: string) {
  workerCsrf = token || '';
}

export function getWorkerCsrf(): string {
  return workerCsrf;
}

function getManagementToken(): string {
  try {
    return useAccessStore().accessToken || '';
  } catch {
    return '';
  }
}

async function parseError(res: Response): Promise<EduApiError> {
  let msg = `请求失败 (${res.status})`;
  let personId: number | undefined;
  try {
    const body = await res.json();
    if (typeof body?.detail === 'string') {
      msg = body.detail;
    } else if (body?.detail && typeof body.detail === 'object') {
      if (typeof body.detail.message === 'string') msg = body.detail.message;
      if (typeof body.detail.person_id === 'number') personId = body.detail.person_id;
    } else if (typeof body?.message === 'string') {
      msg = body.message;
    }
  } catch {
    // keep status fallback
  }
  return new EduApiError(msg, res.status, personId);
}

// Management API client: sends Authorization Bearer JWT, never worker CSRF cookie flow.
export async function eduRequest<T = any>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const headers = new Headers(options.headers || {});
  const token = getManagementToken();
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  if (options.body && !(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  const res = await fetch(EDU_API_BASE + path, {
    ...options,
    headers,
    credentials: 'omit',
  });
  if (!res.ok) {
    throw await parseError(res);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export function eduGet<T = any>(path: string): Promise<T> {
  return eduRequest<T>(path, { method: 'GET' });
}

export function eduPost<T = any>(path: string, body?: any): Promise<T> {
  return eduRequest<T>(path, {
    method: 'POST',
    body: body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body),
  });
}

export function eduPut<T = any>(path: string, body?: any): Promise<T> {
  return eduRequest<T>(path, {
    method: 'PUT',
    body: body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body),
  });
}

export function eduDel<T = any>(path: string): Promise<T> {
  return eduRequest<T>(path, { method: 'DELETE' });
}

export function fetchEduAreas(): Promise<EduAreaContext> {
  return eduGet<EduAreaContext>('/areas');
}

export function eduUploadWithProgress(
  file: Blob,
  kind: string,
  onProgress?: (progress: EduUploadProgress) => void,
  personId?: number,
  filename?: string,
  worker = false,
): Promise<{ id: string; name: string; mime: string; url: string }> {
  return new Promise((resolve, reject) => {
    const fd = new FormData();
    const resolvedName =
      filename || (file instanceof File && file.name ? file.name : kind === 'video' ? 'video.mp4' : 'photo.jpg');
    fd.append('file', file, resolvedName);
    fd.append('kind', kind);
    if (personId !== undefined && personId !== null) {
      fd.append('person_id', String(personId));
    }

    const xhr = new XMLHttpRequest();
    xhr.open('POST', EDU_API_BASE + '/files');
    xhr.withCredentials = worker;
    if (worker) {
      if (workerCsrf) xhr.setRequestHeader('X-CSRF-Token', workerCsrf);
    } else {
      const token = getManagementToken();
      if (token) xhr.setRequestHeader('Authorization', `Bearer ${token}`);
    }

    if (onProgress) {
      xhr.upload.onprogress = (ev) => {
        if (!ev.lengthComputable) return;
        onProgress({
          loaded: ev.loaded,
          total: ev.total,
          percent: Math.min(100, Math.round((ev.loaded / Math.max(ev.total, 1)) * 100)),
        });
      };
    }

    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText));
        } catch {
          reject(new EduApiError('服务器返回格式异常', xhr.status));
        }
        return;
      }
      let msg = `上传失败 (${xhr.status})`;
      try {
        const body = JSON.parse(xhr.responseText);
        if (typeof body?.detail === 'string') msg = body.detail;
      } catch {
        // fallback message
      }
      reject(new EduApiError(msg, xhr.status));
    };
    xhr.onerror = () => reject(new EduApiError('网络异常，请检查连接后重试', 0));
    xhr.send(fd);
  });
}

// Worker H5 API client: NEVER sends Authorization header; strictly uses edu_session cookie + X-CSRF-Token.
export async function workerRequest<T = any>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const headers = new Headers(options.headers || {});
  const method = (options.method || 'GET').toUpperCase();
  if (method !== 'GET' && method !== 'HEAD' && method !== 'OPTIONS' && workerCsrf) {
    headers.set('X-CSRF-Token', workerCsrf);
  }
  if (options.body && !(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  const res = await fetch(EDU_API_BASE + path, {
    ...options,
    headers,
    credentials: 'include',
  });
  if (!res.ok) {
    throw await parseError(res);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export function workerGet<T = any>(path: string): Promise<T> {
  return workerRequest<T>(path, { method: 'GET' });
}

export function workerPost<T = any>(path: string, body?: any): Promise<T> {
  return workerRequest<T>(path, {
    method: 'POST',
    body: body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body),
  });
}

export function workerPut<T = any>(
  path: string,
  body?: any,
  opts: { keepalive?: boolean } = {},
): Promise<T> {
  return workerRequest<T>(path, {
    method: 'PUT',
    keepalive: opts.keepalive,
    body: body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body),
  });
}

export function workerUpload(blob: Blob, kind: string, personId?: number, filename?: string) {
  return eduUploadWithProgress(blob, kind, undefined, personId, filename, true);
}

export function eduAssetUrl(
  assetId?: string | null,
  opts: { thumbnail?: 96 | 320 | 960; download?: boolean; worker?: boolean } = {},
): string {
  if (!assetId) return '';
  const params = new URLSearchParams();
  if (opts.thumbnail) params.set('thumbnail', String(opts.thumbnail));
  if (opts.download) params.set('download', 'true');
  if (!opts.worker) params.set('staff', '1');
  const qs = params.toString();
  return `${EDU_API_BASE}/files/${encodeURIComponent(assetId)}${qs ? '?' + qs : ''}`;
}

export function eduDownloadUrl(url: string, worker = false): string {
  if (!url) return '';
  const prefix = eduBasePrefix();
  const fullPath = url.startsWith('/api/') ? prefix + url : url;
  if (worker) return fullPath;
  const target = new URL(fullPath, window.location.origin);
  if (target.origin !== window.location.origin || !target.pathname.startsWith(EDU_API_BASE + '/files/')) return '';
  target.searchParams.set('staff', '1');
  return target.pathname + target.search;
}

export function triggerEduDownload(url: string, filename?: string) {
  const href = eduDownloadUrl(url, false);
  if (!href) return;
  const a = document.createElement('a');
  a.href = href;
  if (filename) a.download = filename;
  a.rel = 'noopener';
  document.body.appendChild(a);
  a.click();
  a.remove();
}

export async function compressPhotoToLimit(
  blob: Blob,
  maxBytes = 200 * 1024,
  maxSides: number[] = [960, 640],
): Promise<Blob> {
  if (blob.size <= maxBytes && blob.type === 'image/jpeg') return blob;
  const url = URL.createObjectURL(blob);
  try {
    const img = new Image();
    img.src = url;
    await img.decode();
    for (const maxSide of maxSides) {
      const scale = Math.min(1, maxSide / Math.max(img.naturalWidth, img.naturalHeight));
      const canvas = document.createElement('canvas');
      canvas.width = Math.max(1, Math.round(img.naturalWidth * scale));
      canvas.height = Math.max(1, Math.round(img.naturalHeight * scale));
      const ctx = canvas.getContext('2d');
      if (!ctx) break;
      ctx.fillStyle = '#ffffff';
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(img, 0, 0, canvas.width, canvas.height);

      let low = 0.4;
      let high = 0.92;
      let best: Blob | null = null;
      for (let i = 0; i < 6; i++) {
        const mid = (low + high) / 2;
        const candidate = await new Promise<Blob | null>((r) => canvas.toBlob(r, 'image/jpeg', mid));
        if (!candidate) break;
        if (candidate.size <= maxBytes) {
          best = candidate;
          low = mid;
        } else {
          high = mid;
        }
      }
      if (best) return best;
      const fallback = await new Promise<Blob | null>((r) => canvas.toBlob(r, 'image/jpeg', 0.4));
      if (fallback && (fallback.size <= maxBytes || maxSide === maxSides[maxSides.length - 1])) return fallback;
    }
    return blob;
  } finally {
    URL.revokeObjectURL(url);
  }
}

export function formatEduDate(value?: string | null, withTime = false): string {
  if (!value) return '—';
  const parsed = Date.parse(value);
  if (Number.isNaN(parsed)) return value;
  const dt = new Date(parsed);
  const pad = (n: number) => String(n).padStart(2, '0');
  const ymd = `${dt.getFullYear()}-${pad(dt.getMonth() + 1)}-${pad(dt.getDate())}`;
  if (!withTime) return ymd;
  return `${ymd} ${pad(dt.getHours())}:${pad(dt.getMinutes())}`;
}

export function formatBytes(bytes: number): string {
  if (!bytes) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function reviewStatusLabel(status: string): string {
  if (status === 'approved') return '已审核';
  if (status === 'rejected') return '已驳回';
  return '待审核';
}

export interface EntryDefaults {
  company_id: number | null;
  team_id: number | null;
  job: string;
  education: string;
}

export function readEntryDefaults(key: string, organizations: EduOrganization[]): EntryDefaults {
  const fallback: EntryDefaults = {
    company_id: null,
    team_id: null,
    job: '普工',
    education: '',
  };
  try {
    const saved = JSON.parse(localStorage.getItem(key) || 'null');
    if (!saved || typeof saved !== 'object') return fallback;
    const company = organizations.find((o) => o.kind === 'company' && o.id === saved.company_id);
    const team = organizations.find(
      (o) => o.kind === 'team' && o.id === saved.team_id && (!o.parent_id || o.parent_id === company?.id),
    );
    return {
      company_id: company?.id ?? null,
      team_id: team?.id ?? null,
      job: JOB_TYPES.includes(saved.job) ? saved.job : '普工',
      education: EDUCATION_OPTIONS.includes(saved.education) ? saved.education : '',
    };
  } catch {
    return fallback;
  }
}

export function saveEntryDefaults(key: string, value: EntryDefaults) {
  try {
    localStorage.setItem(
      key,
      JSON.stringify({
        company_id: value.company_id,
        team_id: value.team_id,
        job: value.job,
        education: value.education,
      }),
    );
  } catch {
    // ignore storage quota errors
  }
}

const EDU_AREA_FILTER_KEY = 'edu.activeAreaFilter.v1';

function readStoredEduAreaFilter(): number {
  try {
    const raw = sessionStorage.getItem(EDU_AREA_FILTER_KEY);
    if (!raw) return 0;
    const parsed = Number(raw);
    return Number.isInteger(parsed) ? parsed : 0;
  } catch {
    return 0;
  }
}

export const eduAreaFilter = ref<number>(readStoredEduAreaFilter());

export function setEduAreaFilter(value: number) {
  const next = Number.isInteger(value) ? value : 0;
  eduAreaFilter.value = next;
  try {
    sessionStorage.setItem(EDU_AREA_FILTER_KEY, String(next));
  } catch {
    // ignore storage errors
  }
}

export function syncEduAreaFilterWithContext(ctx: EduAreaContext | null): number {
  if (!ctx) {
    setEduAreaFilter(0);
    return 0;
  }
  const cur = eduAreaFilter.value;
  const isValid =
    cur === 0 ||
    (cur === -1 && ctx.is_unrestricted) ||
    ctx.items.some((item) => item.id === cur);
  if (!isValid) {
    setEduAreaFilter(0);
    return 0;
  }
  return cur;
}

export function formatEduAreaScopeLabel(ctx: EduAreaContext | null, filterVal: number): string {
  if (filterVal === -1) return '未分配区域';
  if (filterVal > 0) {
    return ctx?.items.find((a) => a.id === filterVal)?.full_name || '指定区域';
  }
  if (!ctx) return '';
  if (ctx.is_unrestricted) return '全部区域';
  return ctx.managed_area_name || '未绑定区域';
}
