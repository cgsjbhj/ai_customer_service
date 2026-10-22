<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  NButton,
  NDrawer,
  NDrawerContent,
  NEmpty,
  NSelect,
  NSkeleton,
  NSpace,
  NTag,
  NTooltip,
} from 'naive-ui'
import type { SelectOption } from 'naive-ui'
import { message } from '@/plugins/naive-ui'
import {
  clearRoomBindings,
  getRoomBindings,
  saveRoomBindings,
} from '@/api/modules/room'
import type { RoomBindingItem } from '@/api/modules/room'
import type { StaffPublic } from '@/api/modules/staff'

// 统一群绑定编辑抽屉：员工/部门混合多选（部门带成员预览），保存为全量替换。
// 动效标准：绑定 chips 增删用 TransitionGroup（200ms 统一缓动），明细加载用骨架屏。

const props = defineProps<{
  show: boolean
  roomid: string | null
  roomName: string | null
  staffList: StaffPublic[]
  departmentOptions: SelectOption[]
}>()

const emit = defineEmits<{
  (e: 'update:show', value: boolean): void
  (e: 'saved'): void
}>()

const loading = ref(false)
const saving = ref(false)
const items = ref<RoomBindingItem[]>([])
const selectedStaffIds = ref<number[]>([])
const selectedDepartmentIds = ref<number[]>([])

const staffOptions = computed<SelectOption[]>(() =>
  props.staffList.map((s) => ({ label: `${s.name} (${s.wx_user_id})`, value: s.id })),
)

// 部门成员预览：从员工列表按 department_id 推导（与后端实时展开口径一致）
const departmentMembers = computed<Record<number, StaffPublic[]>>(() => {
  const map: Record<number, StaffPublic[]> = {}
  props.staffList.forEach((s) => {
    if (s.department_id != null) {
      map[s.department_id] = map[s.department_id] ?? []
      map[s.department_id].push(s)
    }
  })
  return map
})

const previewMemberNames = computed<Record<number, string>>(() => {
  const names: Record<number, string> = {}
  selectedDepartmentIds.value.forEach((deptId) => {
    const members = departmentMembers.value[deptId] ?? []
    names[deptId] = members.length ? members.map((m) => m.name).join('、') : '（暂无在职成员）'
  })
  return names
})

// 当前绑定 chips：员工/部门分色，部门 chip 悬浮展示成员
const bindingChips = computed(() =>
  items.value.map((item) => ({
    key: `${item.target_type}:${item.target_id}`,
    label: item.target_type === 'department' ? `部门·${item.target_name}` : item.target_name,
    type: item.target_type === 'department' ? ('success' as const) : ('info' as const),
    memberNames:
      item.target_type === 'department' ? item.members.map((m) => m.staff_name).join('、') : '',
  })),
)

async function loadBindings(): Promise<void> {
  if (!props.roomid) return
  loading.value = true
  selectedStaffIds.value = []
  selectedDepartmentIds.value = []
  try {
    const data = await getRoomBindings(props.roomid)
    items.value = data.items
    selectedStaffIds.value = data.items.filter((i) => i.target_type === 'staff').map((i) => i.target_id)
    selectedDepartmentIds.value = data.items
      .filter((i) => i.target_type === 'department')
      .map((i) => i.target_id)
  } finally {
    loading.value = false
  }
}

watch(
  () => [props.show, props.roomid] as const,
  ([show]) => {
    if (show) void loadBindings()
  },
  { immediate: true },
)

function close(): void {
  emit('update:show', false)
}

async function onSave(): Promise<void> {
  if (!props.roomid) return
  saving.value = true
  try {
    await saveRoomBindings({
      roomid: props.roomid,
      staff_ids: selectedStaffIds.value,
      department_ids: selectedDepartmentIds.value,
    })
    message.success('绑定已保存')
    await loadBindings()
    emit('saved')
  } catch {
    /* 错误已由拦截器弹窗 */
  } finally {
    saving.value = false
  }
}

async function onClear(): Promise<void> {
  if (!props.roomid) return
  saving.value = true
  try {
    await clearRoomBindings(props.roomid)
    message.success('绑定已清空')
    await loadBindings()
    emit('saved')
  } catch {
    /* 错误已由拦截器弹窗 */
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <n-drawer
    :show="show"
    :width="420"
    placement="right"
    @update:show="(v: boolean) => emit('update:show', v)"
  >
    <n-drawer-content :title="`管理绑定 — ${roomName || roomid || ''}`" closable>
      <n-space vertical :size="16">
        <!-- 当前绑定（加载骨架屏 / chips 过渡动效） -->
        <div v-if="loading" class="binding-skeleton">
          <n-skeleton :width="'100%'" :height="28" :sharp="false" />
          <n-skeleton :width="'80%'" :height="28" :sharp="false" />
          <n-skeleton :width="'60%'" :height="28" :sharp="false" />
        </div>
        <template v-else>
          <div class="binding-chips-wrap">
            <div v-if="bindingChips.length === 0" class="binding-empty-hint">
              <n-empty size="small" description="暂无绑定" />
            </div>
            <transition-group v-else name="binding-chip" tag="div" class="binding-chips">
              <n-tooltip v-for="chip in bindingChips" :key="chip.key" trigger="hover">
                <template #trigger>
                  <n-tag :type="chip.type" size="small" round class="binding-chip">
                    {{ chip.label }}
                  </n-tag>
                </template>
                <span v-if="chip.memberNames">{{ chip.memberNames }}</span>
                <span v-else>员工绑定</span>
              </n-tooltip>
            </transition-group>
          </div>

          <!-- 编辑器：员工 / 部门混合多选 -->
          <div class="binding-editor">
            <div class="binding-editor-label">绑定员工（可多选）</div>
            <n-select
              v-model:value="selectedStaffIds"
              multiple
              filterable
              clearable
              placeholder="选择员工"
              :options="staffOptions"
              :loading="loading"
            />
          </div>
          <div class="binding-editor">
            <div class="binding-editor-label">绑定部门（可多选，全员生效）</div>
            <n-select
              v-model:value="selectedDepartmentIds"
              multiple
              clearable
              placeholder="选择部门"
              :options="departmentOptions"
              :loading="loading"
            />
            <transition-group v-if="selectedDepartmentIds.length" name="binding-chip" tag="div" class="binding-dept-preview">
              <div v-for="deptId in selectedDepartmentIds" :key="deptId" class="binding-dept-member-line">
                {{ previewMemberNames[deptId] }}
              </div>
            </transition-group>
          </div>
        </template>
      </n-space>
      <template #footer>
        <n-space :size="12">
          <n-button type="primary" :loading="saving" :disabled="loading" @click="onSave">保存</n-button>
          <n-button quaternary type="error" :loading="saving" :disabled="loading" @click="onClear">清空绑定</n-button>
          <n-button quaternary @click="close">取消</n-button>
        </n-space>
      </template>
    </n-drawer-content>
  </n-drawer>
</template>

<style scoped>
/* 统一动效 token：200ms / ease（150–250ms 标准区间内） */
.binding-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.binding-chip {
  transition: all 0.2s ease;
}

.binding-chip-enter-active,
.binding-chip-leave-active {
  transition: all 0.2s ease;
}

.binding-chip-enter-from,
.binding-chip-leave-to {
  opacity: 0;
  transform: translateY(6px) scale(0.92);
}

.binding-chip-leave-active {
  position: absolute;
}

.binding-chip-move {
  transition: transform 0.2s ease;
}

.binding-skeleton {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.binding-empty-hint {
  padding: 12px 0;
}

.binding-editor-label {
  font-size: 13px;
  color: rgba(255, 255, 255, 0.55);
  margin-bottom: 6px;
}

html:not([data-theme='dark']) .binding-editor-label {
  color: rgba(0, 0, 0, 0.55);
}

.binding-dept-preview {
  margin-top: 8px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.binding-dept-member-line {
  font-size: 12px;
  color: rgba(255, 255, 255, 0.45);
  transition: all 0.2s ease;
}

html:not([data-theme='dark']) .binding-dept-member-line {
  color: rgba(0, 0, 0, 0.45);
}
</style>
