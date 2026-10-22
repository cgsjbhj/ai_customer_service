<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import {
  NAvatar,
  NButton,
  NDivider,
  NEmpty,
  NIcon,
  NInput,
  NScrollbar,
  NSpin,
  NTag,
  NText,
  useMessage,
} from 'naive-ui'
import type { Component } from 'vue'
import {
  CustomerServiceOutlined,
  DeleteOutlined,
  MessageOutlined,
  PaperClipOutlined,
  PlusOutlined,
  RobotOutlined,
  SendOutlined,
  ShoppingCartOutlined,
  SmileOutlined,
} from '@vicons/antd'
import type { Agent, Conversation, MessagePair } from '@/api/modules/conversation'
import {
  deleteConversation,
  getAgents,
  getConversations,
  getMessages,
} from '@/api/modules/conversation'
import { useChatWs } from '@/composables/useChatWs'
import { useSystemNotices } from '@/composables/useSystemNotices'
import { useAuth } from '@/composables/useAuth'
import { refresh } from '@/api/modules/auth'

const ICON_MAP: Record<string, Component> = {
  Robot: RobotOutlined,
  CustomerService: CustomerServiceOutlined,
  ShoppingCart: ShoppingCartOutlined,
  Smile: SmileOutlined,
  Message: MessageOutlined,
}

function isUrl(s: string): boolean {
  return s.startsWith('http://') || s.startsWith('https://') || s.startsWith('/')
}
function getIconComponent(name: string): Component | null {
  return ICON_MAP[name] ?? null
}

const message = useMessage()

// 请求序号: 防止快速切换时过期响应覆盖最新数据 (会话列表与历史消息各自独立计数)
let fetchConvSeq = 0
let fetchMsgSeq = 0

const agents = ref<Agent[]>([])
const conversations = ref<Conversation[]>([])
const currentSessionId = ref<string | null>(null)
const messages = ref<MessagePair[]>([])
const { notices, handleWelcome, resetNotices } = useSystemNotices(messages)
const inputText = ref('')
const sending = ref(false)
const selectedAgentId = ref<string>('')
const loadingConversations = ref(false)
const loadingMessages = ref(false)
const loadingAgents = ref(false)
const selectedFiles = ref<File[]>([])
const fileInputRef = ref<HTMLInputElement | null>(null)

// ── WebSocket 对话通道 ──
const TOKEN_KEY = 'token'
const REFRESH_TOKEN_KEY = 'refresh_token'
// msg_id → 占位消息的 question_at, 用于 onReply 配对更新占位项
const pendingByMsgId = new Map<string, number>()
const { clearAuth } = useAuth()

// access_token 提供器: 供 useChatWs 连接/重连前解析
function getAccessToken(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}

// 刷新 access_token: 保留同一 device_id (由后端 refresh claims 维护), 成功后回写 localStorage
async function refreshAccessToken(): Promise<string | null> {
  const rt = localStorage.getItem(REFRESH_TOKEN_KEY)
  if (!rt) return null
  try {
    const res = await refresh(rt)
    localStorage.setItem(TOKEN_KEY, res.access_token)
    if (res.refresh_token) localStorage.setItem(REFRESH_TOKEN_KEY, res.refresh_token)
    return res.access_token
  } catch {
    return null
  }
}

// WS 握手鉴权失败处理: 先尝试 refresh 换取新 access 后重连 (device_id 不变, Redis 同一会话);
// 刷新失败 (会话被吊销 / 网络异常) → 本地登出并跳转登录页。单次失败仅重试一轮, 避免死循环。
let wsAuthFailRefreshed = false
async function handleWsAuthFail(): Promise<void> {
  if (!wsAuthFailRefreshed) {
    wsAuthFailRefreshed = true
    const fresh = await refreshAccessToken()
    if (fresh) {
      wsConnect(fresh, currentSessionId.value ?? undefined)
      return
    }
  }
  wsAuthFailRefreshed = false
  clearAuth()
  message.error('认证失败,请重新登录')
  window.location.href = '/login'
}

const {
  connect: wsConnect,
  sendMessage: wsSend,
  disconnect: wsDisconnect,
  authenticated,
  reconnecting,
} = useChatWs({
  getAccessToken,
  refreshAccessToken,
  onWelcome: (welcome) => {
    wsAuthFailRefreshed = false
    handleWelcome(welcome)
  },
  onReply: (reply) => {
    const { msg_id: replyMsgId, session_id: replySid, ...pair } = reply
    const time = pendingByMsgId.get(replyMsgId)
    pendingByMsgId.delete(replyMsgId)
    const idx = time !== undefined ? messages.value.findIndex((m) => m.question_at === time) : -1
    if (idx !== -1) messages.value[idx] = pair
    // session_id 首次出现 (第2条消息) → 绑定当前会话并刷新会话列表
    if (replySid && replySid !== currentSessionId.value) {
      currentSessionId.value = replySid
      fetchConversations()
    }
    nextTick(() => scrollToBottom())
  },
  onError: (_code, msg, msgId) => {
    if (msgId) {
      const time = pendingByMsgId.get(msgId)
      pendingByMsgId.delete(msgId)
      const idx = time !== undefined ? messages.value.findIndex((m) => m.question_at === time) : -1
      if (idx !== -1) messages.value[idx].answer = `发送失败: ${msg}`
    }
    message.error(msg)
  },
  onAuthFail: () => {
    void handleWsAuthFail()
  },
})

function triggerFilePicker() {
  fileInputRef.value?.click()
}
function handleFileSelect(e: Event) {
  const target = e.target as HTMLInputElement
  if (target.files) {
    for (let i = 0; i < target.files.length; i++) selectedFiles.value.push(target.files[i])
  }
  target.value = ''
}
function removeFile(index: number) {
  selectedFiles.value.splice(index, 1)
}

onMounted(async () => {
  await Promise.all([fetchAgents(), fetchConversations()])
  wsConnect() // 由 useChatWs 解析 token, 过期时先 refresh 再连接
})

async function fetchAgents() {
  loadingAgents.value = true
  try {
    agents.value = await getAgents()
    if (agents.value.length) selectedAgentId.value = agents.value[0].id
  } catch {
    agents.value = []
  } finally {
    loadingAgents.value = false
  }
}

async function fetchConversations() {
  const seq = ++fetchConvSeq
  loadingConversations.value = true
  try {
    const list = await getConversations({ limit: 10, agent_id: selectedAgentId.value || undefined })
    if (seq !== fetchConvSeq) return // 过期响应丢弃
    conversations.value = list
  } catch {
    if (seq !== fetchConvSeq) return
    conversations.value = []
  } finally {
    if (seq === fetchConvSeq) loadingConversations.value = false
  }
}

async function handleCreateConversation() {
  messages.value = []
  resetNotices()
  inputText.value = ''
  currentSessionId.value = null
  wsConnect() // 重连, 新建会话 (不带 session_id, 懒持久化)
}

async function handleSelectConversation(sessionId: string) {
  if (sessionId === currentSessionId.value) return
  currentSessionId.value = sessionId
  messages.value = []
  resetNotices()
  inputText.value = ''
  await fetchMessages(sessionId)
  wsConnect(undefined, sessionId) // 重连, 续聊历史会话
}

async function fetchMessages(sessionId: string) {
  const seq = ++fetchMsgSeq
  loadingMessages.value = true
  try {
    const list = await getMessages({
      session_id: sessionId,
      agent_id: selectedAgentId.value || undefined,
    })
    if (seq !== fetchMsgSeq) return // 过期响应丢弃
    messages.value = list
    await nextTick()
    scrollToBottom()
  } catch {
    if (seq !== fetchMsgSeq) return
    messages.value = []
  } finally {
    if (seq === fetchMsgSeq) loadingMessages.value = false
  }
}

// 切换 Agent 工作区: 清当前会话状态 + 新建模式重连 WS (不带 session_id) + 按新 agent 过滤列表
function handleSelectAgent(agentId: string) {
  if (agentId === selectedAgentId.value && currentSessionId.value === null) {
    selectedAgentId.value = agentId
    return
  }
  selectedAgentId.value = agentId
  currentSessionId.value = null
  messages.value = []
  resetNotices()
  inputText.value = ''
  wsConnect() // 新建模式重连 (不带 session_id)
  fetchConversations() // 内部已带 selectedAgentId 过滤
}

async function handleSendMessage() {
  const text = inputText.value.trim()
  if (!text) return
  if (!authenticated.value) {
    message.warning('正在建立连接,请稍候')
    return
  }
  const now = Date.now()
  sending.value = true
  try {
    const localPair: MessagePair = {
      question_seq_id: 0,
      question: text,
      question_at: now,
      answer_seq_id: 0,
      answer: '',
      answer_at: 0,
      duration_ms: 0,
    }
    messages.value.push(localPair)
    inputText.value = ''
    selectedFiles.value = []
    await nextTick()
    scrollToBottom()
    const msgId = wsSend(
      text,
      currentSessionId.value ? undefined : selectedAgentId.value || undefined,
    )
    pendingByMsgId.set(msgId, now)
  } catch (err: any) {
    message.error(err?.message || '发送失败')
    console.error(err)
  } finally {
    sending.value = false
  }
}

function handleKeydown(e: KeyboardEvent) {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault()
    handleSendMessage()
  }
}

async function handleDeleteConversation(sessionId: string) {
  try {
    await deleteConversation({ session_id: sessionId })
    conversations.value = conversations.value.filter((c) => c.session_id !== sessionId)
    if (currentSessionId.value === sessionId) {
      currentSessionId.value = null
      messages.value = []
      resetNotices()
    }
    message.success('会话已删除')
  } catch {
    /* handled by interceptor */
  }
}

const scrollbarRef = ref<InstanceType<typeof NScrollbar> | null>(null)
function scrollToBottom() {
  scrollbarRef.value?.scrollTo({ top: 999999 })
}

// 轮询已移除: 对话消息改用 WebSocket 实时推送 (见 composables/useChatWs)

function formatTime(ms: number): string {
  if (!ms) return ''
  const d = new Date(ms)
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}:${String(d.getSeconds()).padStart(2, '0')}`
}
function formatDate(iso: string): string {
  const d = new Date(iso)
  return `${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

// 消息流扁平行（通知 + 问答对）: 供 TransitionGroup 直接 v-for（子级带 key 需单层列表）
interface MotionRow {
  key: string
  side: 'user' | 'ai'
  isThinking: boolean
  text: string
  timeLabel: string | null
}

const messageRows = computed<MotionRow[]>(() => {
  const rows: MotionRow[] = []
  notices.value.forEach((n) => {
    rows.push({
      key: `n-${n.at}`,
      side: 'ai',
      isThinking: false,
      text: n.content,
      timeLabel: formatTime(n.at),
    })
  })
  messages.value.forEach((p) => {
    rows.push({
      key: `q-${p.question_at}`,
      side: 'user',
      isThinking: false,
      text: p.question,
      timeLabel: `#${p.question_seq_id} ${formatTime(p.question_at)}`,
    })
    if (p.answer) {
      rows.push({
        key: `a-${p.question_at}`,
        side: 'ai',
        isThinking: false,
        text: p.answer,
        timeLabel: `#${p.answer_seq_id} ${formatTime(p.answer_at)} · ${p.duration_ms}ms`,
      })
    } else {
      rows.push({ key: `t-${p.question_at}`, side: 'ai', isThinking: true, text: '', timeLabel: null })
    }
  })
  return rows
})

// ── 星空 Canvas 动画 ──
const skyCanvas = ref<HTMLCanvasElement | null>(null)
let skyAnimId: number | null = null
let skyStars: any[] = []
let skyMeteors: any[] = []

function initStarrySky() {
  const canvas = skyCanvas.value
  if (!canvas) return
  const ctx = canvas.getContext('2d')
  if (!ctx) return

  const rect = canvas.parentElement!.getBoundingClientRect()
  const w = rect.width
  const h = rect.height
  canvas.width = w
  canvas.height = h

  const STARS_COUNT = 300
  skyStars = []
  for (let i = 0; i < STARS_COUNT; i++) {
    skyStars.push({
      x: Math.random() * w,
      y: Math.random() * h,
      size: Math.random() * 1.8 + 0.3,
      baseBrightness: Math.random() * 0.7 + 0.3,
      twinkleSpeed: Math.random() * 0.025 + 0.008,
      phase: Math.random() * Math.PI * 2,
    })
  }

  function spawnMeteor() {
    const fromLeft = Math.random() > 0.5
    const startX = fromLeft ? -20 : w + 20
    const startY = Math.random() * h * 0.45
    const angle = fromLeft ? Math.random() * 0.5 + 0.2 : Math.PI - (Math.random() * 0.5 + 0.2)
    const speed = Math.random() * 8 + 6
    const length = Math.random() * 70 + 50
    skyMeteors.push({
      x: startX,
      y: startY,
      vx: Math.cos(angle) * speed,
      vy: Math.sin(angle) * speed,
      length,
      life: 0,
      maxLife: Math.random() * 40 + 30,
      width: Math.random() * 1 + 0.8,
      brightness: Math.random() * 0.4 + 0.6,
    })
  }

  function draw(time: number) {
    ctx!.clearRect(0, 0, w, h)
    for (const s of skyStars) {
      const twinkle = 0.5 + 0.5 * Math.sin(time * s.twinkleSpeed + s.phase)
      const alpha = s.baseBrightness * (0.4 + 0.6 * twinkle)
      ctx!.beginPath()
      ctx!.arc(s.x, s.y, s.size, 0, Math.PI * 2)
      ctx!.fillStyle = `rgba(255,255,255,${alpha})`
      ctx!.fill()
      if (s.size > 1.4) {
        const g = ctx!.createRadialGradient(s.x, s.y, 0, s.x, s.y, s.size * 2.8)
        g.addColorStop(0, `rgba(255,240,220,${alpha * 0.15})`)
        g.addColorStop(1, 'rgba(255,240,220,0)')
        ctx!.beginPath()
        ctx!.arc(s.x, s.y, s.size * 2.8, 0, Math.PI * 2)
        ctx!.fillStyle = g
        ctx!.fill()
      }
    }
    for (let i = skyMeteors.length - 1; i >= 0; i--) {
      const m = skyMeteors[i]
      m.x += m.vx
      m.y += m.vy
      m.life++
      if (m.life > m.maxLife || m.x < -200 || m.x > w + 200 || m.y < -200 || m.y > h + 200) {
        skyMeteors.splice(i, 1)
        continue
      }
      const p = m.life / m.maxLife
      const ta = (1 - p) * m.brightness * 0.9
      const spd = Math.sqrt(m.vx * m.vx + m.vy * m.vy)
      if (spd === 0) continue
      const tx = m.x - (m.vx / spd) * m.length
      const ty = m.y - (m.vy / spd) * m.length
      ctx!.beginPath()
      ctx!.arc(m.x, m.y, m.width * 1.6, 0, Math.PI * 2)
      ctx!.fillStyle = `rgba(255,255,255,${ta * 1.2})`
      ctx!.fill()
      const g = ctx!.createLinearGradient(tx, ty, m.x, m.y)
      g.addColorStop(0, 'rgba(255,255,255,0)')
      g.addColorStop(0.3, `rgba(255,240,220,${ta * 0.3})`)
      g.addColorStop(0.7, `rgba(255,220,180,${ta * 0.7})`)
      g.addColorStop(1, `rgba(255,255,255,${ta})`)
      ctx!.beginPath()
      ctx!.moveTo(tx, ty)
      ctx!.lineTo(m.x, m.y)
      ctx!.strokeStyle = g
      ctx!.lineWidth = m.width * 1.2
      ctx!.lineCap = 'round'
      ctx!.stroke()
    }
    if (Math.random() < 0.012 && skyMeteors.length < 8) spawnMeteor()
  }
  function animate(timestamp: number) {
    draw(timestamp / 16)
    skyAnimId = requestAnimationFrame(animate)
  }
  for (let i = 0; i < 3; i++) setTimeout(spawnMeteor, i * 300)
  skyAnimId = requestAnimationFrame(animate)
}

function destroyStarrySky() {
  if (skyAnimId) {
    cancelAnimationFrame(skyAnimId)
    skyAnimId = null
  }
  skyStars = []
  skyMeteors = []
}

onMounted(() => {
  initStarrySky()
})
onUnmounted(() => {
  destroyStarrySky()
  wsDisconnect()
})
</script>

<template>
  <div class="page-root">
    <!-- Agent 栏 -->
    <div class="agent-bar">
      <div class="agent-scroll">
        <div
          v-for="agent in agents"
          :key="agent.id"
          class="agent-card"
          :class="{ 'agent-card--active': selectedAgentId === agent.id }"
          @click="handleSelectAgent(agent.id)"
        >
          <n-avatar v-if="agent.icon && isUrl(agent.icon)" :src="agent.icon" round :size="40" />
          <n-avatar
            v-else-if="agent.icon && getIconComponent(agent.icon)"
            round
            :size="40"
            color="#2d8cf0"
          >
            <n-icon size="22" :component="getIconComponent(agent.icon)!" color="#fff" />
          </n-avatar>
          <n-avatar
            v-else
            round
            :size="40"
            color="#2d8cf0"
            style="color: #fff; font-weight: 600; font-size: 16px"
            >{{ agent.name.charAt(0) }}</n-avatar
          >
          <span class="agent-name">{{ agent.name }}</span>
        </div>
        <div v-if="!agents.length && !loadingAgents" class="agent-empty">
          <n-text depth="3">暂无可用 Agent</n-text>
        </div>
      </div>
    </div>

    <!-- 主体 -->
    <div class="main-body">
      <!-- 左侧会话列表 -->
      <div class="side-panel">
        <n-button type="primary" block :loading="sending" @click="handleCreateConversation">
          <template #icon
            ><n-icon><PlusOutlined /></n-icon></template
          >开启新对话
        </n-button>
        <n-divider style="margin: 12px 0" />
        <div class="conv-list-wrapper">
          <n-scrollbar style="height: 100%">
            <transition-group
              v-if="conversations.length"
              name="motion-list"
              tag="div"
              class="conv-list"
            >
              <div
                v-for="conv in conversations"
                :key="conv.session_id"
                :class="['conv-item', { 'conv-item--active': currentSessionId === conv.session_id }]"
                @click="handleSelectConversation(conv.session_id)"
              >
                <div class="conv-row">
                  <div class="conv-header">
                    <span class="conv-title">{{ conv.title || '新对话' }}</span>
                    <span class="conv-time">{{ formatDate(conv.updated_at) }}</span>
                    <div @click.stop>
                      <n-button
                        text
                        size="tiny"
                        style="color: #c2c2c2; flex-shrink: 0"
                        @click="handleDeleteConversation(conv.session_id)"
                      >
                        <template #icon
                          ><n-icon size="14"><DeleteOutlined /></n-icon
                        ></template>
                      </n-button>
                    </div>
                  </div>
                  <span class="conv-preview">{{ conv.preview || '暂无消息' }}</span>
                </div>
              </div>
            </transition-group>
            <n-empty v-else-if="!loadingConversations" description="暂无会话" />
          </n-scrollbar>
        </div>
      </div>

      <!-- 右侧聊天区 -->
      <div class="chat-area">
        <canvas ref="skyCanvas" class="sky-canvas"></canvas>
        <transition name="motion-reveal" mode="out-in">
          <div v-if="!authenticated && !reconnecting" key="welcome" class="welcome">
            <div class="welcome-inner">
              <n-icon size="72" color="#2d8cf0"><MessageOutlined /></n-icon>
              <n-text tag="h2" class="welcome-title">欢迎使用智能客服</n-text>
              <n-text class="welcome-desc">选择一个会话或开启新对话</n-text>
            </div>
          </div>
          <div v-else key="panel" class="chat-panel">
          <div class="msg-area">
            <n-spin v-if="loadingMessages" style="margin: 48px auto" />
            <n-scrollbar v-else ref="scrollbarRef" style="height: 100%">
              <transition-group name="motion-fade-up" tag="div" class="msg-list">
                <div
                  v-for="row in messageRows"
                  :key="row.key"
                  :class="['msg-row', `msg-row--${row.side}`]"
                >
                  <div :class="['msg-bubble', `msg-bubble--${row.side}`]">
                    <div class="msg-text">
                      <template v-if="row.isThinking"><n-spin size="small" /> 思考中...</template>
                      <template v-else>{{ row.text }}</template>
                    </div>
                    <div v-if="row.timeLabel" class="msg-time">{{ row.timeLabel }}</div>
                  </div>
                </div>
              </transition-group>
            </n-scrollbar>
          </div>
          <div class="input-bar">
            <transition-group
              v-if="selectedFiles && selectedFiles.length > 0"
              name="motion-list"
              tag="div"
              class="files-bar"
            >
              <n-tag
                v-for="(f, i) in selectedFiles"
                :key="`${f.name}-${f.size}-${f.lastModified}`"
                closable
                @close="removeFile(i)"
                style="margin-right: 8px"
                >{{ f.name }}</n-tag
              >
            </transition-group>
            <input
              ref="fileInputRef"
              type="file"
              multiple
              style="display: none"
              @change="handleFileSelect"
            />
            <n-input
              v-model:value="inputText"
              type="textarea"
              :autosize="{ minRows: 1, maxRows: 5 }"
              placeholder="输入消息..."
              :disabled="!authenticated"
              @keydown="handleKeydown"
              class="input-field"
            />
            <div class="input-actions">
              <n-button text size="tiny" class="action-btn" @click="triggerFilePicker">
                <template #icon
                  ><n-icon size="18"><PaperClipOutlined /></n-icon
                ></template>
              </n-button>
              <n-button
                type="primary"
                size="small"
                circle
                :disabled="!inputText.trim()"
                :loading="sending"
                @click="handleSendMessage"
              >
                <template #icon
                  ><n-icon><SendOutlined /></n-icon
                ></template>
              </n-button>
            </div>
          </div>
        </div>
        </transition>
      </div>
    </div>
  </div>
</template>

<style scoped>
/* ── 根 ── */
.page-root {
  height: calc(100vh - 104px);
  display: flex;
  flex-direction: column;
  background: #f5f7f9;
  border-radius: 4px;
  overflow: hidden;
}

/* Agent 栏 */
.agent-bar {
  flex-shrink: 0;
  background: #fff;
  border-bottom: 1px solid #e8eaec;
}
.agent-scroll {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 16px;
  overflow-x: auto;
}
.agent-scroll::-webkit-scrollbar {
  height: 4px;
}
.agent-scroll::-webkit-scrollbar-thumb {
  background: #d9d9d9;
  border-radius: 2px;
}
.agent-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  padding: 8px 16px;
  border: 2px solid transparent;
  border-radius: 8px;
  cursor: pointer;
  flex-shrink: 0;
  min-width: 80px;
  transition:
    background-color var(--motion-duration-fast) var(--motion-ease),
    border-color var(--motion-duration-fast) var(--motion-ease);
}
.agent-card:hover {
  background: #f0f5ff;
}
.agent-card--active {
  border-color: #2d8cf0;
  background: #f0f5ff;
}
.agent-name {
  font-size: 12px;
  color: #515a6e;
}
.agent-empty {
  padding: 8px 16px;
}

/* 主体 */
.main-body {
  flex: 1;
  min-height: 0;
  display: flex;
}

/* 左侧 */
.side-panel {
  width: 300px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  background: #fff;
  border-right: 1px solid #e8eaec;
  padding: 16px;
}
.conv-list-wrapper {
  flex: 1;
  min-height: 0;
  overflow: hidden;
}
.conv-list {
  position: relative; /* motion-list leave 态绝对定位锚点 */
}
.conv-item {
  padding: 12px 16px;
  cursor: pointer;
  border-bottom: 1px solid #efeff5;
  transition: background-color var(--motion-duration-fast) var(--motion-ease);
}
.conv-item:hover {
  background: #f5f7f9;
}
.conv-item--active,
.conv-item--active:hover {
  background: #f0f5ff;
}
.conv-row {
  display: flex;
  flex-direction: column;
  gap: 4px;
  overflow: hidden;
}
.conv-header {
  display: flex;
  align-items: center;
  gap: 4px;
}
.conv-title {
  flex: 1;
  min-width: 0;
  font-size: 14px;
  font-weight: 600;
  color: #333639;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.conv-time {
  font-size: 12px;
  color: #808695;
  flex-shrink: 0;
}
.conv-preview {
  font-size: 12px;
  color: #515a6e;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 右侧 */
.chat-area {
  flex: 1;
  min-width: 0;
  position: relative;
  background: radial-gradient(ellipse at bottom, #1b2735 0%, #090a0f 100%);
}
.welcome {
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  position: relative;
  z-index: 1;
}
.sky-canvas {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
}

.welcome-inner {
  text-align: center;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 16px;
  position: relative;
  z-index: 1;
  background: rgba(255, 255, 255, 0.08);
  backdrop-filter: blur(12px);
  padding: 48px 64px;
  border-radius: 16px;
  border: 1px solid rgba(255, 255, 255, 0.1);
}
.welcome-title {
  margin: 0;
  font-size: 24px;
  font-weight: 600;
  color: #fff;
}
.welcome-desc {
  margin: 0;
  font-size: 14px;
  color: rgba(255, 255, 255, 0.6);
}
.welcome-inner .n-icon {
  filter: drop-shadow(0 0 8px rgba(45, 140, 240, 0.5));
}
.chat-panel {
  height: 100%;
  display: flex;
  flex-direction: column;
  position: relative;
  z-index: 1;
}
.msg-area {
  flex: 1;
  min-height: 0;
  overflow: hidden;
  padding: 16px 24px;
  background: rgba(245, 247, 249, 0);
}
.msg-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-bottom: 16px;
}
.msg-row {
  display: flex;
}
.msg-row--user {
  justify-content: flex-end;
}
.msg-row--ai {
  justify-content: flex-start;
}
.msg-bubble {
  max-width: 70%;
  padding: 12px 16px;
  border-radius: 8px;
  word-wrap: break-word;
  white-space: pre-wrap;
  line-height: 1.57;
  font-size: 14px;
}
.msg-bubble--user {
  background: #2d8cf0;
  color: #fff;
  border-bottom-right-radius: 2px;
}
.msg-bubble--ai {
  background: #fff;
  color: #333639;
  border: 1px solid #e8eaec;
  border-bottom-left-radius: 2px;
}
.msg-text {
  margin-bottom: 4px;
}
.msg-time {
  font-size: 12px;
  opacity: 0.65;
  text-align: right;
}
.msg-bubble--ai .msg-time {
  text-align: left;
  color: #808695;
}
.input-bar {
  background: rgba(255, 255, 255, 0.95);
  border: 1px solid rgba(232, 234, 236, 0.8);
  border-radius: 12px;
  padding: 8px 8px 8px 16px;
  margin: 12px 24px 16px;
  display: flex;
  flex-direction: column;
}
.input-field {
  margin-bottom: 4px;
}
.files-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding-bottom: 4px;
  position: relative; /* motion-list leave 态绝对定位锚点 */
}
.input-actions {
  display: flex;
  justify-content: flex-end;
  align-items: center;
  gap: 8px;
  align-self: flex-end;
}
.action-btn {
  flex-shrink: 0;
}
</style>
