/**
 * 绑定自动维护 API（spec: binding-sync）
 * 提案列表/审核决策 + 规则集读写 + 模式与状态。
 */
import request from '@/api/request'

export interface ProposalItem {
  id: number
  roomid: string
  old_room_name: string | null
  new_room_name: string | null
  current_binding: string
  inferred_binding: string
  rule_desc: string
  source: string
  status: string
  decided_by: string | null
}

export interface ProposalListData {
  items: ProposalItem[]
  page: number
  page_size: number
  total: number
}

export interface BindingRule {
  type: 'prefix' | 'code' | 'contains'
  pattern: string
  staff: string[]
}

export interface BindingRulesData {
  rules: BindingRule[]
  is_default: boolean
}

export interface BindingSyncStatus {
  mode: 'off' | 'review' | 'auto'
  pending_count: number
  is_default_rules: boolean
}

export function listProposals(params: { status?: string; page?: number; page_size?: number }): Promise<ProposalListData> {
  return request.post('/binding-sync/proposals/list', params) as unknown as Promise<ProposalListData>
}

export function decideProposal(id: number, action: 'approve' | 'reject'): Promise<ProposalItem> {
  return request.post('/binding-sync/proposals/decide', { id, action }) as unknown as Promise<ProposalItem>
}

export function getBindingRules(): Promise<BindingRulesData> {
  return request.post('/binding-sync/rules/get') as unknown as Promise<BindingRulesData>
}

export function saveBindingRules(rules: BindingRule[]): Promise<BindingRulesData> {
  return request.post('/binding-sync/rules/save', { rules }) as unknown as Promise<BindingRulesData>
}

export function saveBindingMode(mode: string): Promise<BindingSyncStatus> {
  return request.post('/binding-sync/mode/save', { mode }) as unknown as Promise<BindingSyncStatus>
}

export function getBindingSyncStatus(): Promise<BindingSyncStatus> {
  return request.post('/binding-sync/status') as unknown as Promise<BindingSyncStatus>
}
