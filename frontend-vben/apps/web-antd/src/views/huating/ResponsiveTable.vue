<script lang="ts" setup>
import type { TableProps } from 'ant-design-vue';
import { computed } from 'vue';
import { Table } from 'ant-design-vue';

defineOptions({ inheritAttrs: false });
const props = defineProps<{ columns: NonNullable<TableProps['columns']> }>();

const columnsWithLabels = computed(() => props.columns.map((column) => ({
  ...column,
  customCell: (...args: Parameters<NonNullable<typeof column.customCell>>) => ({
    ...column.customCell?.(...args),
    'data-field-label': typeof column.title === 'string' ? column.title : undefined,
    role: 'cell',
  }),
})));
</script>

<template>
  <div class="record-table">
    <Table v-bind="$attrs" :columns="columnsWithLabels" :custom-row="() => ({ role: 'row' })">
      <template #bodyCell="cell"><slot name="bodyCell" v-bind="cell" /></template>
    </Table>
  </div>
</template>

<style lang="scss" scoped>
.record-table {
  container-type: inline-size;
  min-inline-size: 0;
}

@mixin stacked-records {
  .record-table :deep(.ant-table-content) { overflow: visible !important; }
  .record-table :deep(.ant-table-content table) {
    display: block;
    min-inline-size: 0 !important;
    inline-size: 100% !important;
  }
  .record-table :deep(.ant-table-thead),
  .record-table :deep(colgroup),
  .record-table :deep(.ant-table-measure-row) { display: none; }

  .record-table :deep(.ant-table-tbody) { display: grid; gap: 0.75rem; }
  .record-table :deep(.ant-table-row) {
    display: grid;
    min-inline-size: 0;
    border: 1px solid hsl(var(--border));
    border-radius: 8px;
    background: hsl(var(--card));
    padding: 0.5rem 0.75rem;
  }
  .record-table :deep(.ant-table-row > td[data-field-label]) {
    position: relative;
    display: block;
    min-inline-size: 0;
    border: 0 !important;
    background: transparent !important;
    padding: 0.35rem 0 0.35rem 5.5em !important;
    white-space: normal;
    overflow-wrap: anywhere;
  }
  .record-table :deep(td[data-field-label]::before) {
    position: absolute;
    inset-inline-start: 0;
    inline-size: 5em;
    color: hsl(var(--muted-foreground));
    content: attr(data-field-label);
  }
  .record-table :deep(.ant-table-row > td:first-child) { font-weight: 600; }
  .record-table :deep(.ant-table-row .ant-btn-link) {
    block-size: auto;
    max-inline-size: 100%;
    padding-inline: 0;
    text-align: start;
    white-space: normal;
    overflow-wrap: anywhere;
  }
  .record-table :deep(.ant-table-row .ant-progress) { max-inline-size: 100%; }
  .record-table :deep(.ant-table-row .ant-space) { flex-wrap: wrap; }
  .record-table :deep(.ant-table-placeholder),
  .record-table :deep(.ant-table-placeholder > td) { display: block; }
}

@container (max-width: 39rem) {
  @include stacked-records;
}

@supports not (container-type: inline-size) {
  @media (max-width: 767px) {
    @include stacked-records;
  }
}
</style>
