<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { NButton, NCard, NInputNumber, NSpace, NSwitch, NText } from 'naive-ui'
import { message } from '@/plugins/naive-ui'
import { getReplyTimeoutConfig, saveReplyTimeoutConfig } from '@/api/modules/system-config'

// 控制中心（窄边界）：超时提醒开关/阈值配置 + 绑定/员工管理入口聚合，不承载其他业务职能。
// 动效：卡片级联入场（motion-stagger），反馈走 message 离散 API。

const router = useRouter()
const loading = ref(false)
const saving = ref(false)
const enabled = ref(false)
const thresholdSeconds = ref(900)

async function load(): Promise<void> {
  loading.value = true
  try {
    const config = await getReplyTimeoutConfig()
    enabled.value = config.enabled
    thresholdSeconds.value = config.threshold_seconds
  } finally {
    loading.value = false
  }
}

async function onSave(): Promise<void> {
  saving.value = true
  try {
    const config = await saveReplyTimeoutConfig({
      enabled: enabled.value,
      threshold_seconds: thresholdSeconds.value,
    })
    enabled.value = config.enabled
    thresholdSeconds.value = config.threshold_seconds
    message.success('已保存，下一轮扫描生效')
  } catch {
    /* 错误已由拦截器弹窗 */
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  void load()
})
</script>

<template>
  <div class="console-view motion-stagger">
    <n-card title="超时回复提醒" :bordered="false" class="config-card" :loading="loading">
      <n-space vertical :size="14">
        <n-space align="center" :size="12">
          <n-text>提醒开关</n-text>
          <n-switch v-model:value="enabled" />
          <n-text depth="3">{{ enabled ? '开启：超时未回复将推送企微应用提醒' : '关闭：不产生任何提醒' }}</n-text>
        </n-space>
        <n-space align="center" :size="12">
          <n-text>超时阈值（秒）</n-text>
          <n-input-number
            v-model:value="thresholdSeconds"
            :min="60"
            :max="3600"
            :step="60"
            style="width: 160px"
          />
          <n-text depth="3">客户消息超过该时长未获有效回复即提醒（60-3600）</n-text>
        </n-space>
        <n-space>
          <n-button type="primary" :loading="saving" @click="onSave">保存</n-button>
        </n-space>
      </n-space>
    </n-card>

    <n-card title="快捷入口" :bordered="false" class="config-card">
      <n-space :size="12">
        <n-button ghost type="primary" @click="router.push({ name: 'rooms' })">群绑定管理</n-button>
        <n-button ghost type="primary" @click="router.push({ name: 'staff' })">员工管理</n-button>
      </n-space>
    </n-card>
  </div>
</template>

<style scoped>
.console-view {
  padding: 16px;
}

.config-card {
  margin-bottom: 16px;
}
</style>
