<script setup lang="ts">
import { h, onMounted, reactive, ref } from 'vue'
import type { VNodeChild } from 'vue'
import {
  NButton,
  NDataTable,
  NInput,
  NInputNumber,
  NModal,
  NPopconfirm,
  NSelect,
  NSkeleton,
  NSpace,
  NTag,
} from 'naive-ui'
import type { DataTableColumns } from 'naive-ui'
import type { SelectMixedOption } from 'naive-ui/es/select/src/interface'
import { message } from '@/plugins/naive-ui'
import {
  createRegistrationCode,
  deleteRegistrationCode,
  listRegistrationCodes,
  RegistrationCodeStatus,
} from '@/api/modules/registration-code'
import type { RegistrationCodePublic } from '@/api/modules/registration-code'

const items = ref<RegistrationCodePublic[]>([])
const loading = ref(false)
const firstLoaded = ref(false)
const statusFilter = ref<RegistrationCodeStatus | null>(null)

const statusOptions = [
  { label: '全部', value: null },
  { label: '可用', value: RegistrationCodeStatus.Active },
  { label: '已耗尽', value: RegistrationCodeStatus.Exhausted },
] as SelectMixedOption[]

const pagination = reactive({
  page: 1,
  pageSize: 10,
  itemCount: 0,
  showSizePicker: true,
  pageSizes: [10, 20, 50],
})

const dialogVisible = ref(false)
const form = reactive({ code: '', quantity: 1 })

function renderActions(row: RegistrationCodePublic): VNodeChild {
  return h(
    NPopconfirm,
    { onPositiveClick: () => onDelete(row) },
    {
      default: () => '确认删除该注册码？',
      trigger: () => h(NButton, { size: 'small', type: 'error' }, { default: () => '删除' }),
    },
  )
}

const columns: DataTableColumns<RegistrationCodePublic> = [
  { title: 'ID', key: 'id', width: 80 },
  { title: '注册码', key: 'code' },
  { title: '剩余次数', key: 'quantity', width: 100 },
  {
    title: '状态',
    key: 'status',
    width: 100,
    render: (row) =>
      h(
        NTag,
        {
          type: row.status === RegistrationCodeStatus.Exhausted ? 'warning' : 'success',
          size: 'small',
        },
        { default: () => (row.status === RegistrationCodeStatus.Exhausted ? '已耗尽' : '可用') },
      ),
  },
  { title: '创建时间', key: 'created_at' },
  { title: '操作', key: 'actions', width: 100, render: renderActions },
]

async function load(): Promise<void> {
  loading.value = true
  try {
    const res = await listRegistrationCodes({
      page: pagination.page,
      page_size: pagination.pageSize,
      status: statusFilter.value ?? undefined,
    })
    items.value = res
    pagination.itemCount =
      (pagination.page - 1) * pagination.pageSize +
      res.length +
      (res.length === pagination.pageSize ? pagination.pageSize : 0)
  } finally {
    loading.value = false
    firstLoaded.value = true
  }
}

function onStatusChange(): void {
  pagination.page = 1
  load()
}

function onPageChange(page: number): void {
  pagination.page = page
  load()
}

function onPageSizeChange(size: number): void {
  pagination.pageSize = size
  pagination.page = 1
  load()
}

function openCreate(): void {
  form.code = ''
  form.quantity = 1
  dialogVisible.value = true
}

async function onSave(): Promise<void> {
  if (!form.quantity || form.quantity < 1) {
    message.error('数量必须大于 0')
    return
  }
  await createRegistrationCode({ code: form.code || null, quantity: form.quantity })
  message.success('已创建')
  dialogVisible.value = false
  await load()
}

async function onDelete(row: RegistrationCodePublic): Promise<void> {
  await deleteRegistrationCode(row.id)
  message.success('已删除')
  await load()
}

onMounted(() => {
  load()
})
</script>

<template>
  <n-space vertical :size="16">
    <n-space align="center" :size="8">
      <n-select
        v-model:value="statusFilter"
        :options="statusOptions"
        style="width: 160px"
        @update:value="onStatusChange"
      />
      <n-button type="primary" @click="openCreate">新增注册码</n-button>
    </n-space>

    <transition name="motion-fade" mode="out-in">
      <div v-if="!firstLoaded" key="skeleton" class="skeleton-shimmer table-skeleton">
        <n-skeleton :width="'100%'" :height="34" :sharp="false" />
        <n-skeleton v-for="i in 5" :key="i" :width="'100%'" :height="42" :sharp="false" />
      </div>
      <n-data-table
        v-else
        key="table"
        remote
        :columns="columns"
        :data="items"
        :loading="loading"
        :pagination="pagination"
        :bordered="false"
        @update:page="onPageChange"
        @update:page-size="onPageSizeChange"
      />
    </transition>
  </n-space>

  <n-modal v-model:show="dialogVisible" preset="card" title="新增注册码" style="width: 480px">
    <n-space vertical :size="16">
      <div>
        <div class="field-label">注册码（留空自动生成）</div>
        <n-input v-model:value="form.code" placeholder="留空则自动生成唯一注册码" />
      </div>
      <div>
        <div class="field-label">可用次数</div>
        <n-input-number v-model:value="form.quantity" :min="1" :max="9999" style="width: 100%" />
      </div>
    </n-space>
    <template #footer>
      <n-space justify="end">
        <n-button @click="dialogVisible = false">取消</n-button>
        <n-button type="primary" @click="onSave">创建</n-button>
      </n-space>
    </template>
  </n-modal>
</template>

<style scoped>
.field-label {
  margin-bottom: 8px;
  font-size: 14px;
  font-weight: 500;
  color: #333;
}
</style>
