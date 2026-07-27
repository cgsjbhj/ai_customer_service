import request from '@/api/request'

export enum RegistrationCodeStatus {
  Active = 0,
  Exhausted = 1,
}

export interface RegistrationCodePublic {
  id: number
  code: string
  quantity: number
  status: number
  created_at: string
}

export interface RegistrationCodeCreate {
  code?: string | null
  quantity: number
}

export interface RegistrationCodeListParams {
  page?: number
  page_size?: number
  status?: RegistrationCodeStatus
}

export function listRegistrationCodes(
  params: RegistrationCodeListParams = {},
): Promise<RegistrationCodePublic[]> {
  return request.get('/registration-codes', { params }) as unknown as Promise<
    RegistrationCodePublic[]
  >
}

export function createRegistrationCode(
  data: RegistrationCodeCreate,
): Promise<RegistrationCodePublic> {
  return request.post('/registration-codes', data) as unknown as Promise<RegistrationCodePublic>
}

export function deleteRegistrationCode(codeId: number): Promise<RegistrationCodePublic> {
  return request.delete(
    `/registration-codes/${codeId}`,
  ) as unknown as Promise<RegistrationCodePublic>
}
