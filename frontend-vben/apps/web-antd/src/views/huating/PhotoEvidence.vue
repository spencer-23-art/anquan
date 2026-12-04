<script lang="ts" setup>
import { ref, watch } from 'vue';
import { Image } from 'ant-design-vue';
import { protectedPhotoPaths } from '#/api/fieldwork';
import { requestClient } from '#/api/request';
import { photoTime } from './fieldMedia';
const props = defineProps<{ value?: string; alt: string }>();
const photos = ref<Array<{ path: string; url?: string }>>([]);
const loading = ref(false);
watch(() => props.value, async (value, _old, cleanup) => {
  const controller = new AbortController();
  const urls: string[] = [];
  cleanup(() => {
    controller.abort();
    urls.forEach((url) => URL.revokeObjectURL(url));
  });
  const paths = protectedPhotoPaths(value);
  photos.value = [];
  loading.value = Boolean(paths.length);
  const result = await Promise.all(paths.map(async (path) => {
    try {
      const blob = await requestClient.get<Blob>(path, { responseType: 'blob', signal: controller.signal });
      if (!controller.signal.aborted && blob.type.startsWith('image/')) {
        const url = URL.createObjectURL(blob);
        urls.push(url);
        return { path, url };
      }
    } catch { /* Keep the unavailable item visible without exposing credentials. */ }
    return { path };
  }));
  if (!controller.signal.aborted) {
    photos.value = result;
    loading.value = false;
  }
}, { immediate: true });
</script>

<template>
  <p v-if="loading" class="text-muted-foreground text-xs" role="status">正在加载照片…</p>
  <Image.PreviewGroup v-else>
    <div class="grid grid-cols-2 gap-2 sm:grid-cols-3">
      <figure v-for="photo in photos" :key="photo.path" class="min-w-0">
        <Image v-if="photo.url" :src="photo.url" :alt="alt" root-class-name="w-full" class="h-24! w-full object-contain" />
        <p v-else class="text-muted-foreground text-xs">照片不可用</p>
        <figcaption v-if="photoTime(photo.path)" class="text-muted-foreground text-xs">{{ photoTime(photo.path) }}</figcaption>
      </figure>
    </div>
  </Image.PreviewGroup>
</template>
