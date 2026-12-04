<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue';
import { message } from 'ant-design-vue';
import { BookOpenText, Camera, ClipboardCheck, Plus, ShieldCheck } from '@vben/icons';
import {
  EDUCATION_OPTIONS,
  EduApiError,
  JOB_TYPES,
  compressPhotoToLimit,
  eduAssetUrl,
  eduPost,
  eduPut,
  eduUploadWithProgress,
  readEntryDefaults,
  saveEntryDefaults,
  triggerEduDownload,
  type EduAreaOption,
  type EduOcrResult,
  type EduOrganization,
  type EduPerson,
  type EduPersonDetail,
} from '#/api/edu';
import CertificateEditor, { type CertificateDraft } from './CertificateEditor.vue';
import EduImageLightbox from './EduImageLightbox.vue';
import EduModal from './EduModal.vue';
import IdCardScanner from './IdCardScanner.vue';
import QuickCameraModal from './QuickCameraModal.vue';

const props = withDefaults(
  defineProps<{
    open: boolean;
    person?: EduPerson | EduPersonDetail | null;
    organizations: EduOrganization[];
    areas?: EduAreaOption[];
    defaultAreaId?: number | null;
    storageScope?: string;
    autoOpenCamera?: boolean;
  }>(),
  {
    person: null,
    areas: () => [],
    defaultAreaId: null,
    storageScope: 'edu-entry-defaults',
    autoOpenCamera: false,
  },
);

const emit = defineEmits<{
  (e: 'update:open', value: boolean): void;
  (e: 'saved', person: EduPerson): void;
  (e: 'openExisting', personId: number): void;
}>();

const saving = ref(false);
const photoUploading = ref(false);
const medicalUploading = ref(false);
const duplicatePersonId = ref<number | null>(null);
const errorText = ref('');
const ocrRecognized = ref(false);
const scannerRef = ref<InstanceType<typeof IdCardScanner> | null>(null);
const certExpanded = ref(false);
const avatarLightboxOpen = ref(false);
const medicalLightboxOpen = ref(false);
const quickCamOpen = ref(false);
const quickCamMode = ref<'avatar' | 'medical'>('avatar');

const form = reactive({
  name: '',
  id_card: '',
  nation: '汉',
  phone: '',
  address: '',
  education: '',
  region: '',
  emergency_contact: '',
  emergency_phone: '',
  remark: '',
  area_id: undefined as number | undefined,
  company_id: undefined as number | undefined,
  team_id: undefined as number | undefined,
  job: '普工',
  photo_id: '' as string,
  id_asset_id: '' as string,
  medical_asset_id: '' as string,
  medical_mime: '' as string,
  medical_name: '' as string,
});

const certificates = ref<CertificateDraft[]>([]);

const isMedicalImage = computed(
  () => Boolean(form.medical_asset_id) && (!form.medical_mime || form.medical_mime.startsWith('image/')),
);

const companies = computed(() =>
  props.organizations.filter((o) => o.kind === 'company').map((o) => ({ label: o.name, value: o.id })),
);

const teams = computed(() =>
  props.organizations
    .filter((o) => o.kind === 'team' && (!form.company_id || !o.parent_id || o.parent_id === form.company_id))
    .map((o) => ({ label: o.name, value: o.id })),
);

function resetForm() {
  duplicatePersonId.value = null;
  errorText.value = '';
  ocrRecognized.value = false;
  certificates.value = [];
  certExpanded.value = false;

  if (props.person) {
    form.name = props.person.name || '';
    form.id_card = props.person.id_card || '';
    form.nation = props.person.nation || '汉';
    form.phone = props.person.phone || '';
    form.address = props.person.address || '';
    form.education = props.person.education || '';
    form.region = props.person.region || '';
    form.emergency_contact = props.person.emergency_contact || '';
    form.emergency_phone = props.person.emergency_phone || '';
    form.remark = props.person.remark || '';
    form.area_id = props.person.area_id ?? undefined;
    form.company_id = props.person.company_id ?? undefined;
    form.team_id = props.person.team_id ?? undefined;
    form.job = props.person.job || '普工';
    form.photo_id = props.person.photo_id || '';
    form.id_asset_id = props.person.id_asset_id || '';
    form.medical_asset_id = props.person.medical_asset_id || '';
    form.medical_mime =
      props.person.medical_asset_mime ||
      ('medical_report' in props.person ? props.person.medical_report?.mime : '') ||
      '';
    form.medical_name =
      props.person.medical_asset_name ||
      ('medical_report' in props.person ? props.person.medical_report?.name : '') ||
      '';
    return;
  }

  const defaults = readEntryDefaults(props.storageScope, props.organizations);
  form.name = '';
  form.id_card = '';
  form.nation = '汉';
  form.phone = '';
  form.address = '';
  form.education = defaults.education;
  form.region = '';
  form.emergency_contact = '';
  form.emergency_phone = '';
  form.remark = '';
  form.area_id = props.defaultAreaId ?? (props.areas.length === 1 ? props.areas[0]?.id : undefined);
  form.company_id = defaults.company_id ?? undefined;
  form.team_id = defaults.team_id ?? undefined;
  form.job = defaults.job;
  form.photo_id = '';
  form.id_asset_id = '';
  form.medical_asset_id = '';
  form.medical_mime = '';
  form.medical_name = '';
}

watch(
  () => [props.open, props.person?.id],
  ([isOpen]) => {
    if (isOpen) {
      resetForm();
    } else {
      quickCamOpen.value = false;
    }
  },
  { immediate: true },
);

function onCompanyChange(raw: string) {
  const val = raw ? Number(raw) : undefined;
  form.company_id = val;
  if (form.team_id) {
    const t = props.organizations.find((o) => o.id === form.team_id);
    if (t && t.parent_id && t.parent_id !== val) {
      form.team_id = undefined;
    }
  }
}

function onOcrResult(res: EduOcrResult) {
  if (res.name) form.name = res.name;
  if (res.id_card) form.id_card = res.id_card;
  if (res.nation) form.nation = res.nation;
  if (res.address) form.address = res.address;
  if (res.asset_id) form.id_asset_id = res.asset_id;
  ocrRecognized.value = true;
  if (res.id_valid) {
    message.success('身份证识别完成，请核对字段后保存');
  } else {
    message.warning('识别完成，请人工核对身份证号是否正确');
  }
}

function openQuickCam(mode: 'avatar' | 'medical') {
  scannerRef.value?.stopStream();
  quickCamMode.value = mode;
  quickCamOpen.value = true;
}

async function onQuickCamCapture(file: File) {
  const mode = quickCamMode.value;
  if (mode === 'avatar') {
    photoUploading.value = true;
    try {
      const compressed = await compressPhotoToLimit(file, 200 * 1024);
      const uploaded = await eduUploadWithProgress(
        compressed,
        'photo',
        undefined,
        props.person?.id,
        'avatar.jpg',
      );
      form.photo_id = uploaded.id;
      message.success('人员头像已拍照保存');
    } catch (err: any) {
      message.error(err?.message || '头像上传失败');
    } finally {
      photoUploading.value = false;
    }
    return;
  }

  medicalUploading.value = true;
  try {
    const isImage = file.type.startsWith('image/') || /\.(jpe?g|png|webp|bmp|gif)$/i.test(file.name);
    const payload: Blob = isImage ? await compressPhotoToLimit(file, 800 * 1024, [1600, 1280]) : file;
    const uploaded = await eduUploadWithProgress(
      payload,
      'medical_report',
      undefined,
      props.person?.id,
      file.name || (isImage ? 'medical-report.jpg' : '体检报告'),
    );
    form.medical_asset_id = uploaded.id;
    form.medical_mime = uploaded.mime;
    form.medical_name = uploaded.name;
    message.success(isImage ? '体检报告已拍照保存' : '体检报告文档已保存');
  } catch (err: any) {
    message.error(err?.message || '体检报告保存失败');
  } finally {
    medicalUploading.value = false;
  }
}

function previewMedical() {
  if (!form.medical_asset_id) return;
  if (isMedicalImage.value) {
    medicalLightboxOpen.value = true;
    return;
  }
  if (form.medical_mime === 'application/pdf') {
    window.open(eduAssetUrl(form.medical_asset_id), '_blank', 'noopener');
    return;
  }
  triggerEduDownload(eduAssetUrl(form.medical_asset_id, { download: true }), form.medical_name || '体检报告');
}

function addCertificate() {
  certExpanded.value = true;
  certificates.value.push({ name: '', number: '', expires_on: '', asset_id: null });
}

function toggleCertificatesPanel() {
  scannerRef.value?.stopStream();
  certExpanded.value = !certExpanded.value;
  if (certExpanded.value && certificates.value.length === 0) {
    certificates.value.push({ name: '', number: '', expires_on: '', asset_id: null });
  }
}

async function handleSubmit() {
  errorText.value = '';
  duplicatePersonId.value = null;
  if (!form.name.trim() || form.name.trim().length < 2) {
    errorText.value = '请填写至少 2 字的姓名';
    return;
  }
  if (form.id_card.trim().length !== 18) {
    errorText.value = '请填写 18 位身份证号';
    return;
  }
  const validCerts = certificates.value
    .filter((c) => c.name.trim() || c.asset_id || c.number.trim())
    .map((c) => ({
      name: c.name.trim(),
      number: c.number.trim(),
      expires_on: c.expires_on.trim(),
      asset_id: c.asset_id || null,
    }));
  if (validCerts.some((c) => c.name.length < 2)) {
    errorText.value = '请填写每张新增资质证书的名称（至少 2 个字）或移除空证书行';
    return;
  }

  const payload = {
    name: form.name.trim(),
    id_card: form.id_card.trim().toUpperCase(),
    nation: form.nation.trim() || '汉',
    phone: form.phone.trim(),
    address: form.address.trim(),
    education: form.education.trim(),
    region: form.region.trim(),
    emergency_contact: form.emergency_contact.trim(),
    emergency_phone: form.emergency_phone.trim(),
    remark: form.remark.trim(),
    area_id: form.area_id ?? null,
    company_id: form.company_id ?? null,
    team_id: form.team_id ?? null,
    job: form.job.trim() || '普工',
    photo_id: form.photo_id || null,
    id_asset_id: form.id_asset_id || null,
    medical_asset_id: form.medical_asset_id || null,
    certificates: validCerts,
  };

  saving.value = true;
  try {
    const saved = props.person
      ? await eduPut<EduPerson>(`/people/${props.person.id}`, payload)
      : await eduPost<EduPerson>('/people', payload);

    if (!props.person) {
      saveEntryDefaults(props.storageScope, {
        company_id: payload.company_id,
        team_id: payload.team_id,
        job: payload.job,
        education: payload.education,
      });
    }
    message.success(props.person ? '人员档案已更新' : '人员档案已保存');
    emit('saved', saved);
    emit('update:open', false);
  } catch (err: any) {
    if (err instanceof EduApiError && err.personId) {
      duplicatePersonId.value = err.personId;
    }
    errorText.value = err?.message || '保存失败，请检查输入信息';
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <EduModal
    :open="open"
    :title="person ? '编辑人员档案' : '录入新人员'"
    wide
    frosted-sheet
    swipe-to-close
    :close-disabled="saving"
    @update:open="emit('update:open', $event)"
  >
    <form class="edu-editor-layout" @submit.prevent="handleSubmit">
      <!-- Column 01: ID Scanner First, then Equal 3-Button Row (Avatar + Certificates + Medical Report) -->
      <div class="edu-editor-scan">
        <div class="edu-section-caption">
          <span>01</span>
          <strong>身份证智能识别</strong>
        </div>

        <IdCardScanner
          ref="scannerRef"
          :current-asset-id="form.id_asset_id"
          :active="open"
          :auto-open="Boolean(autoOpenCamera && !person)"
          @result="onOcrResult"
          @error="(msg) => (errorText = msg)"
        />

        <div class="edu-person-media-row">
          <button
            type="button"
            :class="['edu-media-tile', { 'is-filled': Boolean(form.photo_id) }]"
            :disabled="photoUploading"
            aria-label="拍摄人员头像"
            @click="openQuickCam('avatar')"
          >
            <span class="edu-media-tile-icon">
              <img v-if="form.photo_id" :src="eduAssetUrl(form.photo_id, { thumbnail: 320 })" alt="人员头像" />
              <Camera v-else :size="20" />
            </span>
            <strong>人员头像 <span style="color: var(--edu-danger);">*</span></strong>
            <small>{{ photoUploading ? '保存中…' : form.photo_id ? '已拍 · 重拍' : '必填 · 拍照' }}</small>
          </button>

          <button
            type="button"
            :class="['edu-media-tile', { 'is-active': certExpanded, 'is-filled': certificates.length > 0 }]"
            :aria-expanded="certExpanded"
            @click="toggleCertificatesPanel"
          >
            <span class="edu-media-tile-icon">
              <ClipboardCheck :size="20" />
            </span>
            <strong>资质证件</strong>
            <small>{{ certificates.length ? `已添 ${certificates.length} 份` : '选填 · 拍照' }}</small>
          </button>

          <button
            type="button"
            :class="['edu-media-tile', { 'is-filled': Boolean(form.medical_asset_id) }]"
            :disabled="medicalUploading"
            aria-label="拍摄或上传体检报告"
            @click="openQuickCam('medical')"
          >
            <span class="edu-media-tile-icon">
              <img
                v-if="form.medical_asset_id && isMedicalImage"
                :src="eduAssetUrl(form.medical_asset_id, { thumbnail: 320 })"
                alt="体检报告"
              />
              <BookOpenText v-else-if="form.medical_asset_id" :size="20" />
              <ShieldCheck v-else :size="20" />
            </span>
            <strong>体检报告</strong>
            <small>
              {{
                medicalUploading
                  ? '保存中…'
                  : form.medical_asset_id
                    ? isMedicalImage
                      ? '已拍 · 重拍'
                      : '已传文档 · 更换'
                    : '选填 · 拍照'
              }}
            </small>
          </button>
        </div>

        <div :class="['edu-certificate-panel', { expanded: certExpanded }]">
          <div class="edu-certificate-panel-clip">
            <CertificateEditor
              v-for="(cert, idx) in certificates"
              :key="idx"
              :model-value="cert"
              :person-id="person?.id"
              @update:model-value="(val) => (certificates[idx] = val)"
              @remove="certificates.splice(idx, 1)"
            />
            <button type="button" class="edu-btn soft block sm" @click="addCertificate">
              <Plus :size="14" /> 增加证件
            </button>
          </div>
        </div>
      </div>

      <!-- Column 02: Compact Floating-Label Info Form -->
      <div>
        <div class="edu-section-caption">
          <span>02</span>
          <strong>核对并完善人员信息</strong>
          <span v-if="ocrRecognized" class="edu-badge green" style="margin-left: auto;">已识别</span>
        </div>

        <div v-if="errorText" class="edu-form-error" style="display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;">
          <span>{{ errorText }}</span>
          <button
            v-if="duplicatePersonId"
            type="button"
            class="edu-btn sm"
            @click="emit('openExisting', duplicatePersonId!); emit('update:open', false);"
          >
            打开已有档案
          </button>
        </div>

        <div class="edu-form-grid">
          <div class="edu-field">
            <div class="edu-field-control">
              <input v-model="form.name" placeholder="请输入真实姓名" required />
              <label>姓名 *</label>
            </div>
          </div>

          <div class="edu-field">
            <div class="edu-field-control">
              <input v-model="form.id_card" maxlength="18" class="edu-mono" placeholder="18 位居民身份证号" required />
              <label>身份证号 *</label>
            </div>
          </div>

          <div class="edu-field">
            <div class="edu-field-control">
              <input v-model="form.phone" type="tel" placeholder="手机号码" />
              <label>联系电话</label>
            </div>
          </div>

          <div class="edu-field">
            <div class="edu-field-control">
              <input v-model="form.nation" placeholder="汉" />
              <label>民族</label>
            </div>
          </div>

          <div v-if="areas.length > 0" class="edu-field">
            <div class="edu-field-control label-raised">
              <select :value="form.area_id ?? ''" @change="form.area_id = ($event.target as HTMLSelectElement).value ? Number(($event.target as HTMLSelectElement).value) : undefined">
                <option value="">{{ defaultAreaId ? '默认归属主区域' : '暂未分配区域' }}</option>
                <option v-for="a in areas" :key="a.id" :value="a.id">{{ a.full_name }}</option>
              </select>
              <label>所属区域</label>
            </div>
          </div>

          <div class="edu-field">
            <div class="edu-field-control label-raised">
              <select :value="form.company_id ?? ''" @change="onCompanyChange(($event.target as HTMLSelectElement).value)">
                <option value="">暂未分配</option>
                <option v-for="c in companies" :key="c.value" :value="c.value">{{ c.label }}</option>
              </select>
              <label>所属单位</label>
            </div>
          </div>

          <div class="edu-field">
            <div class="edu-field-control label-raised">
              <select :value="form.team_id ?? ''" @change="form.team_id = ($event.target as HTMLSelectElement).value ? Number(($event.target as HTMLSelectElement).value) : undefined">
                <option value="">暂未分配</option>
                <option v-for="t in teams" :key="t.value" :value="t.value">{{ t.label }}</option>
              </select>
              <label>所属班组</label>
            </div>
          </div>

          <div class="edu-field">
            <div class="edu-field-control label-raised">
              <select v-model="form.job">
                <option v-for="j in JOB_TYPES" :key="j" :value="j">{{ j }}</option>
              </select>
              <label>工种 / 岗位 *</label>
            </div>
          </div>

          <div class="edu-field">
            <div class="edu-field-control label-raised">
              <select v-model="form.education">
                <option value="">请选择</option>
                <option v-for="ed in EDUCATION_OPTIONS" :key="ed" :value="ed">{{ ed }}</option>
              </select>
              <label>文化程度</label>
            </div>
          </div>

          <div class="edu-field span-2">
            <div class="edu-field-control">
              <input v-model="form.address" placeholder="身份证住址或现居地" />
              <label>常住地址</label>
            </div>
          </div>
        </div>

        <div class="edu-form-footer">
          <button type="button" class="edu-btn" @click="emit('update:open', false)">取消</button>
          <button type="submit" class="edu-btn primary" :disabled="saving">
            {{ saving ? '正在保存…' : '保存人员档案' }}
          </button>
        </div>
      </div>
    </form>

    <EduImageLightbox
      v-model:open="avatarLightboxOpen"
      :src="form.photo_id ? eduAssetUrl(form.photo_id) : ''"
      :title="form.name ? `${form.name} 人员正面照` : '人员头像'"
    />

    <EduImageLightbox
      v-model:open="medicalLightboxOpen"
      :src="form.medical_asset_id ? eduAssetUrl(form.medical_asset_id) : ''"
      :title="form.name ? `${form.name} 体检报告` : '体检报告'"
    />

    <QuickCameraModal
      v-model:open="quickCamOpen"
      :mode="quickCamMode"
      :title="quickCamMode === 'avatar' ? '拍摄人员头像' : '体检报告'"
      :current-asset-id="quickCamMode === 'avatar' ? form.photo_id : form.medical_asset_id"
      :uploading="quickCamMode === 'avatar' ? photoUploading : medicalUploading"
      @capture="onQuickCamCapture"
      @preview="quickCamMode === 'avatar' ? (avatarLightboxOpen = true) : previewMedical()"
    />
  </EduModal>
</template>
