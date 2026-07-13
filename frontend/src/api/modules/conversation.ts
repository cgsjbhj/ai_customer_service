import request from '@/api/request'

// ── 类型定义 ──────────────────────────────────────────────

export interface Agent {
  id: string
  name: string
  icon?: string // 图片 URL
  description?: string
}

export interface MessagePair {
  question_seq_id: number // 提问序号 (会话内自增)
  question: string
  question_at: number     // 毫秒级时间戳
  answer_seq_id: number   // 回答序号 (会话内自增)
  answer: string
  answer_at: number       // 毫秒级时间戳
  duration_ms: number     // LLM 回答耗时 ms
}

export interface Conversation {
  id: number
  session_id: string
  agent_id?: string
  title: string
  preview: string
  updated_at: string
  message_count: number
  messages?: MessagePair[] // 列表接口不返回, 详情接口返回
}

// ── 请求体类型 ────────────────────────────────────────────

export interface ListConversationsRequest {
  limit?: number
  agent_id?: string
}

export interface CreateConversationRequest {
  session_id: string
  agent_id?: string
}

export interface ListMessagesRequest {
  session_id: string
  agent_id?: string
}

export interface SendMessageRequest {
  session_id: string
  agent_id?: string
  content: string
  type: 'text'
}

export interface PollMessagesRequest {
  session_id: string
  after_seq_id: number
}

// ── API 函数 (全部 POST) ──────────────────────────────────

export function getAgents(): Promise<Agent[]> {
  return request.post('/agents/list', {}) as unknown as Promise<Agent[]>
}

export function getConversations(data: ListConversationsRequest = {}): Promise<Conversation[]> {
  return request.post('/conversations/list', {
    limit: data.limit ?? 10,
    agent_id: data.agent_id,
  }) as unknown as Promise<Conversation[]>
}

export function createConversation(data: CreateConversationRequest): Promise<Conversation> {
  return request.post('/conversations/create', data) as unknown as Promise<Conversation>
}

/** 获取消息历史 (返回 MessagePair 数组) */
export function getMessages(data: ListMessagesRequest): Promise<MessagePair[]> {
  return request.post('/conversations/messages/list', data) as unknown as Promise<MessagePair[]>
}

/** 发送消息 (返回 MessagePair: question + answer) */
export function sendMessage(data: SendMessageRequest): Promise<MessagePair> {
  return request.post('/conversations/messages/send', data) as unknown as Promise<MessagePair>
}

/** 轮询新消息 (返回 answer_seq_id > after_seq_id 的补全消息) */
export function pollMessages(data: PollMessagesRequest): Promise<MessagePair[]> {
  return request.post('/conversations/messages/poll', data) as unknown as Promise<MessagePair[]>
}

/** 删除会话 */
export function deleteConversation(data: { session_id: string }): Promise<{ deleted: boolean }> {
  return request.post('/conversations/delete', data) as unknown as Promise<{ deleted: boolean }>
}
