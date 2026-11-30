import { onMounted, ref, shallowRef } from 'vue';

export function useRecords<T>(fetchRows: () => Promise<T[]>) {
  const rows = shallowRef<T[]>([]);
  const loading = ref(false);
  const failed = ref(false);
  async function load() {
    if (loading.value) return;
    loading.value = true;
    failed.value = false;
    try {
      rows.value = await fetchRows();
    } catch {
      failed.value = true;
    } finally {
      loading.value = false;
    }
  }
  onMounted(load);
  return { rows, loading, failed, load };
}
