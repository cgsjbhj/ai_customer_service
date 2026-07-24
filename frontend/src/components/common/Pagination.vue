<script setup lang="ts">
/**
 * GPagination — 全局共用分页组件
 *
 * 封装 Naive UI NPagination，统一分页大小选项为 10/20/50/100
 * 支持 v-model:page 和 v-model:pageSize 双向绑定
 */
import { NPagination } from 'naive-ui'

const props = withDefaults(
  defineProps<{
    /** 当前页码（v-model） */
    page?: number
    /** 每页条数（v-model） */
    pageSize?: number
    /** 总条数 */
    total: number
    /** 分页大小选项 */
    pageSizeOptions?: number[]
    /** 是否禁用 */
    disabled?: boolean
    /** 大小 */
    size?: 'small' | 'medium' | 'large'
    /** 是否显示快速跳转 */
    showQuickJumper?: boolean
  }>(),
  {
    page: 1,
    pageSize: 20,
    pageSizeOptions: () => [10, 20, 50, 100],
    disabled: false,
    size: 'small',
    showQuickJumper: false,
  },
)

const emit = defineEmits<{
  'update:page': [page: number]
  'update:pageSize': [pageSize: number]
}>()

function onUpdatePage(p: number) {
  emit('update:page', p)
}

function onUpdatePageSize(ps: number) {
  emit('update:pageSize', ps)
}
</script>

<template>
  <div class="gpagination-wrapper">
    <NPagination
      :page="props.page"
      :page-size="props.pageSize"
      :item-count="props.total"
      :page-sizes="props.pageSizeOptions"
      :show-size-picker="true"
      :show-quick-jumper="props.showQuickJumper"
      :disabled="props.disabled"
      :size="props.size"
      @update:page="onUpdatePage"
      @update:page-size="onUpdatePageSize"
    />
  </div>
</template>

<style scoped>
.gpagination-wrapper {
  display: flex;
  justify-content: center;
  padding-top: 16px;
}
</style>
