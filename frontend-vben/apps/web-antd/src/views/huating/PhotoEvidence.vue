<script lang="ts" setup>
import { Image } from 'ant-design-vue';
import { fileUrls } from '#/api/fieldwork';
import { photoTime } from './fieldMedia';
defineProps<{ value?: string; alt: string }>();
</script>

<template>
  <Image.PreviewGroup>
    <div class="grid grid-cols-2 gap-2 sm:grid-cols-3">
      <figure v-for="url in fileUrls(value)" :key="url" class="min-w-0">
        <Image :src="url" :alt="alt" root-class-name="w-full" class="h-24! w-full object-contain" />
        <figcaption v-if="photoTime(url)" class="text-muted-foreground text-xs">{{ photoTime(url) }}</figcaption>
      </figure>
    </div>
  </Image.PreviewGroup>
</template>
