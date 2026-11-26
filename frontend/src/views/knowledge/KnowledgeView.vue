<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from 'vue'
import {
  NButton,
  NDataTable,
  NForm,
  NFormItem,
  NInput,
  NInputNumber,
  NModal,
  NPopconfirm,
  NSelect,
  NSpace,
  NTag,
  NUpload,
  NCard,
  NGrid,
  NGi,
} from 'naive-ui'
import type { DataTableColumns, UploadFileInfo } from 'naive-ui'
import { message } from '@/plugins/naive-ui'
import {
  createKnowledge,
  deleteKnowledge,
  importKnowledge,
  listKnowledge,
  setKnowledgeStatus,
  updateKnowledge,
} from '@/api/modules/knowledge'
import type { KnowledgeItem, KnowledgeListResponse, KnowledgeUpdate } from '@/api/modules/knowledge'
import PageLayout from '@/components/common/PageLayout.vue'

// ── 状态 ──────────────────────────────────────────────
const items = ref<KnowledgeItem[]>([])
const loading = ref(false)
const listResp = ref<KnowledgeListResponse | null>(null)
const cursors = reactive<number[]>([]) // 历史游标栈, 用于上一页

// 搜索条件
const searchForm = reactive({
  keyword: '',
  uploader: '',
  business_module: '',
  status: null as number | null,
})

const pageSize = ref(20)
const pageSizeOptions = [10, 20, 50, 100]

// ── 导入对话框 ──────────────────────────────────────
const importVisible = ref(false)
const importFile = ref<File | null>(null)
const importKnowledgeBaseId = ref('default')
const importBusinessModule = ref('')
const importSubmitting = ref(false)

// ── 新增 QA 对话框 ──────────────────────────────────
const createVisible = ref(false)
const createSubmitting = ref(false)
const createForm = reactive({
  question: '',
  answer: '',
  knowledge_base_id: 'default',
  business_module: '',
})

// ── 编辑对话框 ──────────────────────────────────────
const editVisible = ref(false)
const editSubmitting = ref(false)
// 编辑形态: row.question 非空为 QA 型(question/answer 双框), 否则纯文本型(original_text 单框)
const editIsQa = ref(false)
const editForm = reactive({
  id: 0,
  original_text: '',
  question: '',
  answer: '',
  status: 1,
  business_module: '',
  hotness: 0,
})

// ── 表格列 ──────────────────────────────────────────
const columns: DataTableColumns<KnowledgeItem> = [
  { title: 'ID', key: 'id', width: 70 },
  { title: '文件名', key: 'file_name', width: 140, ellipsis: { tooltip: true } },
  { title: '行号', key: 'line_number', width: 70 },
  { title: '上传人', key: 'uploader', width: 100 },
  {
    title: '上传时间',
    key: 'upload_time',
    width: 170,
    render: (row) => formatTime(row.upload_time),
  },
  { title: '文件类型', key: 'file_type', width: 80 },
  { title: '业务模块', key: 'business_module', width: 100 },
  {
    title: '状态',
    key: 'status',
    width: 80,
    render: (row) =>
      h(
        NTag,
        { type: row.status === 1 ? 'success' : 'error', size: 'small' },
        { default: () => (row.status === 1 ? '启用' : '禁用') },
      ),
  },
  {
    title: '原始文本',
    key: 'original_text',
    width: 250,
    ellipsis: { tooltip: true },
  },
  {
    title: '内容大小',
    key: 'content_size',
    width: 90,
    render: (row) => `${row.content_size} 字符`,
  },
  { title: '召回次数', key: 'recall_count', width: 90 },
  {
    title: '热度',
    key: 'hotness',
    width: 70,
    render: (row) =>
      h(
        NTag,
        { type: row.hotness > 5 ? 'warning' : 'default', size: 'small' },
        { default: () => row.hotness.toString() },
      ),
  },
  {
    title: '操作',
    key: 'actions',
    width: 260,
    render: (row) => {
      return h(
        NSpace,
        { size: 6 },
        {
          default: () => [
            h(NButton, { size: 'small', onClick: () => openEdit(row) }, { default: () => '编辑' }),
            h(
              NButton,
              {
                size: 'small',
                type: row.status === 1 ? 'warning' : 'success',
                onClick: () => onToggleStatus(row),
              },
              { default: () => (row.status === 1 ? '禁用' : '启用') },
            ),
            h(
              NPopconfirm,
              {
                onPositiveClick: () => onDelete(row),
              },
              {
                default: () => '确认物理删除该条知识？',
                trigger: () =>
                  h(NButton, { size: 'small', type: 'error' }, { default: () => '删除' }),
              },
            ),
          ],
        },
      )
    },
  },
]

// ── 辅助函数 ──────────────────────────────────────
function formatTime(ms: number): string {
  if (!ms) return '-'
  const d = new Date(ms)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}

// ── 数据加载 ──────────────────────────────────────
async function load(reset = false): Promise<void> {
  if (reset) {
    cursors.length = 0
  }
  loading.value = true
  try {
    const cursor = cursors.length > 0 ? cursors[cursors.length - 1] : null
    const data = await listKnowledge({
      cursor,
      page_size: pageSize.value,
      uploader: searchForm.uploader || undefined,
      business_module: searchForm.business_module || undefined,
      status: searchForm.status ?? undefined,
      keyword: searchForm.keyword || undefined,
    })
    listResp.value = data
    items.value = data.items
  } finally {
    loading.value = false
  }
}

function onSearch(): void {
  load(true)
}

function onNextPage(): void {
  if (listResp.value?.next_cursor) {
    cursors.push(listResp.value.next_cursor)
    load(false)
  }
}

function onPrevPage(): void {
  if (cursors.length > 0) {
    cursors.pop()
    load(false)
  }
}

const hasNextPage = computed(() => !!listResp.value?.next_cursor)
const hasPrevPage = computed(() => cursors.length > 0)

function onPageSizeChange(value: number): void {
  pageSize.value = value
  load(true)
}

// ── 导入功能 ──────────────────────────────────────
function openImport(): void {
  importVisible.value = true
  importFile.value = null
  importKnowledgeBaseId.value = 'default'
  importBusinessModule.value = ''
}

function onImportFileChange(options: { file: UploadFileInfo; fileList: UploadFileInfo[] }): void {
  const f = options.file
  if (f.file) {
    importFile.value = f.file
  }
}

async function onImportSubmit(): Promise<void> {
  if (!importFile.value) {
    message.warning('请选择文件')
    return
  }
  if (!importKnowledgeBaseId.value.trim()) {
    message.warning('请输入知识库 ID')
    return
  }
  importSubmitting.value = true
  try {
    await importKnowledge(
      importFile.value,
      importKnowledgeBaseId.value,
      importBusinessModule.value || undefined,
    )
    message.success('导入任务已提交，后台处理中')
    importVisible.value = false
    load(true)
  } catch (e: any) {
    message.error(e?.response?.data?.msg || '导入失败')
  } finally {
    importSubmitting.value = false
  }
}

// ── 新增 QA ──────────────────────────────────────
function openCreate(): void {
  createVisible.value = true
  createForm.question = ''
  createForm.answer = ''
  createForm.knowledge_base_id = 'default'
  createForm.business_module = ''
}

async function onCreateSubmit(): Promise<void> {
  if (!createForm.question.trim()) {
    message.warning('请输入问题')
    return
  }
  if (!createForm.answer.trim()) {
    message.warning('请输入回答')
    return
  }
  if (!createForm.knowledge_base_id.trim()) {
    message.warning('请输入知识库 ID')
    return
  }
  createSubmitting.value = true
  try {
    await createKnowledge({
      question: createForm.question,
      answer: createForm.answer,
      knowledge_base_id: createForm.knowledge_base_id,
      business_module: createForm.business_module || undefined,
    })
    message.success('新增成功')
    createVisible.value = false
    load(true)
  } catch (e: any) {
    message.error(e?.response?.data?.msg || '新增失败')
  } finally {
    createSubmitting.value = false
  }
}

// ── 编辑功能 ──────────────────────────────────────
function openEdit(row: KnowledgeItem): void {
  editForm.id = row.id
  editForm.original_text = row.original_text
  editForm.question = row.question
  editForm.answer = row.answer
  editForm.status = row.status
  editForm.business_module = row.business_module
  editForm.hotness = row.hotness
  editIsQa.value = row.question.trim() !== ''
  editVisible.value = true
}

async function onEditSubmit(): Promise<void> {
  if (editIsQa.value) {
    if (!editForm.question.trim()) {
      message.warning('请输入问题')
      return
    }
    if (!editForm.answer.trim()) {
      message.warning('请输入回答')
      return
    }
  }
  editSubmitting.value = true
  try {
    // 载荷按编辑形态二选一: QA 型传 question/answer, 纯文本型传 original_text, 互斥不同传
    const payload: KnowledgeUpdate = editIsQa.value
      ? {
          id: editForm.id,
          question: editForm.question,
          answer: editForm.answer,
          status: editForm.status,
          business_module: editForm.business_module || undefined,
          hotness: editForm.hotness,
        }
      : {
          id: editForm.id,
          original_text: editForm.original_text || undefined,
          status: editForm.status,
          business_module: editForm.business_module || undefined,
          hotness: editForm.hotness,
        }
    await updateKnowledge(payload)
    message.success('编辑成功')
    editVisible.value = false
    load(false)
  } catch (e: any) {
    message.error(e?.response?.data?.msg || '编辑失败')
  } finally {
    editSubmitting.value = false
  }
}

// ── 状态切换 ──────────────────────────────────────
async function onToggleStatus(row: KnowledgeItem): Promise<void> {
  const targetStatus = row.status === 1 ? 0 : 1
  try {
    await setKnowledgeStatus({ id: row.id, status: targetStatus })
    message.success(targetStatus === 1 ? '已启用' : '已禁用')
    load(false)
  } catch (e: any) {
    message.error(e?.response?.data?.msg || '操作失败')
  }
}

// ── 删除 ──────────────────────────────────────────
async function onDelete(row: KnowledgeItem): Promise<void> {
  try {
    await deleteKnowledge({ id: row.id })
    message.success('删除成功')
    load(true)
  } catch (e: any) {
    message.error(e?.response?.data?.msg || '删除失败')
  }
}

// ── 初始化 ────────────────────────────────────────
onMounted(() => {
  load(true)
})
</script>

<template>
  <div class="knowledge-view">
    <PageLayout>
      <template #header>
        <n-card title="知识库" :bordered="false" class="search-card">
          <n-grid :cols="24" :x-gap="12" :y-gap="12">
            <n-gi :span="6">
              <n-input
                v-model:value="searchForm.keyword"
                placeholder="原始文本搜索"
                clearable
                @keyup.enter="onSearch"
              />
            </n-gi>
            <n-gi :span="4">
              <n-input
                v-model:value="searchForm.uploader"
                placeholder="上传人"
                clearable
                @keyup.enter="onSearch"
              />
            </n-gi>
            <n-gi :span="4">
              <n-input
                v-model:value="searchForm.business_module"
                placeholder="业务模块名"
                clearable
                @keyup.enter="onSearch"
              />
            </n-gi>
            <n-gi :span="3">
              <n-select
                v-model:value="searchForm.status"
                placeholder="状态"
                clearable
                :options="[
                  { label: '启用', value: 1 },
                  { label: '禁用', value: 0 },
                ]"
              />
            </n-gi>
            <n-gi :span="2">
              <n-select
                :value="pageSize"
                placeholder="每页条数"
                :options="pageSizeOptions.map((n) => ({ label: `${n}条`, value: n }))"
                @update:value="onPageSizeChange"
              />
            </n-gi>
            <n-gi :span="5" style="display: flex; gap: 8px; align-items: flex-start">
              <n-button type="primary" @click="onSearch">搜索</n-button>
              <n-button @click="openCreate">新增 QA</n-button>
              <n-button @click="openImport">导入知识</n-button>
            </n-gi>
          </n-grid>
        </n-card>
      </template>

      <n-card
        :bordered="false"
        class="table-card"
        content-style="flex: 1; min-height: 0; display: flex; flex-direction: column;"
      >
        <n-data-table
          :columns="columns"
          :data="items"
          :loading="loading"
          :bordered="false"
          :single-line="false"
          :flex-height="true"
          style="flex: 1; min-height: 0"
          size="small"
          class="knowledge-table"
        />
      </n-card>

      <template #footer>
        <div class="pagination-bar">
          <n-space align="center">
            <n-text depth="3">
              共 {{ items.length }} 条
              <template v-if="hasNextPage">, 还有更多</template>
            </n-text>
            <n-button size="small" :disabled="!hasPrevPage" @click="onPrevPage">上一页</n-button>
            <n-button size="small" :disabled="!hasNextPage" @click="onNextPage">下一页</n-button>
          </n-space>
        </div>
      </template>
    </PageLayout>

    <!-- 导入对话框 -->
    <n-modal v-model:show="importVisible" title="导入知识" preset="card" style="width: 520px">
      <n-form label-placement="top">
        <n-form-item label="选择文件">
          <n-upload
            :max="1"
            :default-upload="false"
            accept=".txt,.csv,.xlsx"
            @change="onImportFileChange"
          >
            <n-button>选择文件</n-button>
          </n-upload>
        </n-form-item>
        <n-form-item label="知识库 ID">
          <n-input v-model:value="importKnowledgeBaseId" placeholder="请输入知识库 ID" />
        </n-form-item>
        <n-form-item label="业务模块名 (可选)">
          <n-input v-model:value="importBusinessModule" placeholder="请输入业务模块名" />
        </n-form-item>
      </n-form>
      <template #footer>
        <n-space justify="end">
          <n-button @click="importVisible = false">取消</n-button>
          <n-button type="primary" :loading="importSubmitting" @click="onImportSubmit"
            >确认导入</n-button
          >
        </n-space>
      </template>
    </n-modal>

    <!-- 新增 QA 对话框 -->
    <n-modal v-model:show="createVisible" title="新增 QA" preset="card" style="width: 520px">
      <n-form label-placement="top">
        <n-form-item label="问题">
          <n-input
            v-model:value="createForm.question"
            type="textarea"
            :rows="4"
            show-count
            :maxlength="500"
            placeholder="请输入问题"
          />
        </n-form-item>
        <n-form-item label="回答">
          <n-input
            v-model:value="createForm.answer"
            type="textarea"
            :rows="6"
            show-count
            :maxlength="5000"
            placeholder="请输入回答"
          />
        </n-form-item>
        <n-form-item label="知识库 ID">
          <n-input v-model:value="createForm.knowledge_base_id" placeholder="请输入知识库 ID" />
        </n-form-item>
        <n-form-item label="业务模块名 (可选)">
          <n-input v-model:value="createForm.business_module" placeholder="请输入业务模块名" />
        </n-form-item>
      </n-form>
      <template #footer>
        <n-space justify="end">
          <n-button @click="createVisible = false">取消</n-button>
          <n-button type="primary" :loading="createSubmitting" @click="onCreateSubmit"
            >确认新增</n-button
          >
        </n-space>
      </template>
    </n-modal>

    <!-- 编辑对话框 -->
    <n-modal v-model:show="editVisible" title="编辑知识" preset="card" style="width: 640px">
      <n-form label-placement="top">
        <n-form-item v-if="editIsQa" label="问题">
          <n-input
            v-model:value="editForm.question"
            type="textarea"
            :rows="4"
            show-count
            :maxlength="500"
            placeholder="请输入问题"
          />
        </n-form-item>
        <n-form-item v-else label="原始文本">
          <n-input
            v-model:value="editForm.original_text"
            type="textarea"
            :rows="6"
            placeholder="原始文本内容"
          />
        </n-form-item>
        <n-form-item v-if="editIsQa" label="回答">
          <n-input
            v-model:value="editForm.answer"
            type="textarea"
            :rows="6"
            show-count
            :maxlength="5000"
            placeholder="请输入回答"
          />
        </n-form-item>
        <n-grid :cols="3" :x-gap="12">
          <n-gi>
            <n-form-item label="状态">
              <n-select
                v-model:value="editForm.status"
                :options="[
                  { label: '启用', value: 1 },
                  { label: '禁用', value: 0 },
                ]"
              />
            </n-form-item>
          </n-gi>
          <n-gi>
            <n-form-item label="业务模块名">
              <n-input v-model:value="editForm.business_module" placeholder="业务模块名" />
            </n-form-item>
          </n-gi>
          <n-gi>
            <n-form-item label="热度标记 (0-9)">
              <n-input-number v-model:value="editForm.hotness" :min="0" :max="9" />
            </n-form-item>
          </n-gi>
        </n-grid>
      </n-form>
      <template #footer>
        <n-space justify="end">
          <n-button @click="editVisible = false">取消</n-button>
          <n-button type="primary" :loading="editSubmitting" @click="onEditSubmit">保存</n-button>
        </n-space>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
.search-card {
  margin-bottom: 16px;
}

.table-card {
  flex: 1;
  min-height: 0;
}

.pagination-bar {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
  padding-top: 12px;
}

.knowledge-table {
  margin-top: 0;
}
</style>
