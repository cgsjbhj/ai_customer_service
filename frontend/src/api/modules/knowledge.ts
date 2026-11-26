import request from '@/api/request'

export interface KnowledgeItem {
  id: number
  file_name: string
  line_number: number
  uploader: string
  upload_time: number
  last_modified_time: number
  upload_source: number
  file_type: string
  knowledge_base_id: string
  content_md5: string
  business_module: string
  status: number
  original_text: string
  answer: string
  question: string
  content_size: number
  recall_count: number
  hotness: number
  created_at: string
  updated_at: string
}

export interface ImportTaskResponse {
  task_id: string
  message: string
}

export interface KnowledgeListResponse {
  items: KnowledgeItem[]
  next_cursor: number | null
  page_size: number
}

export interface KnowledgeListParams {
  cursor?: number | null
  page_size?: number
  uploader?: string
  business_module?: string
  status?: number
  keyword?: string
}

export interface KnowledgeCreate {
  question: string
  answer: string
  knowledge_base_id: string
  business_module?: string
}

export interface KnowledgeUpdate {
  id: number
  original_text?: string
  question?: string
  answer?: string
  status?: number
  business_module?: string
  hotness?: number
}

export interface SetStatus {
  id: number
  status: number
}

export interface DeleteReq {
  id: number
}

export async function importKnowledge(
  file: File,
  knowledgeBaseId: string,
  businessModule?: string,
): Promise<ImportTaskResponse> {
  const formData = new FormData()
  formData.append('file', file)
  formData.append('knowledge_base_id', knowledgeBaseId)
  if (businessModule) {
    formData.append('business_module', businessModule)
  }
  return request.post<ImportTaskResponse, ImportTaskResponse>('/knowledge/import', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
}

export async function createKnowledge(data: KnowledgeCreate): Promise<KnowledgeItem> {
  return request.post('/knowledge/create', data) as unknown as Promise<KnowledgeItem>
}

export async function listKnowledge(
  params: KnowledgeListParams = {},
): Promise<KnowledgeListResponse> {
  return request.post('/knowledge/list', params) as unknown as Promise<KnowledgeListResponse>
}

export async function updateKnowledge(data: KnowledgeUpdate): Promise<KnowledgeItem> {
  return request.post('/knowledge/update', data) as unknown as Promise<KnowledgeItem>
}

export async function setKnowledgeStatus(data: SetStatus): Promise<KnowledgeItem> {
  return request.post('/knowledge/set-status', data) as unknown as Promise<KnowledgeItem>
}

export async function deleteKnowledge(data: DeleteReq): Promise<void> {
  return request.post('/knowledge/delete', data) as unknown as Promise<void>
}
