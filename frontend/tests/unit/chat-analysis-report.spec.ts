import { beforeEach, describe, expect, it, vi } from 'vitest'

const mockPost = vi.fn()

vi.mock('@/api/request', () => ({
  default: {
    post: mockPost,
  },
}))

describe('chat analysis report API', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('requests dual-track staff timeliness', async () => {
    const response = {
      exclusive: { coverage: {}, departments: [], unassigned_department_staffs: [] },
      shared: { coverage: {}, team: {}, individual_contrib: [] },
      unmatched_responders: [],
    }
    mockPost.mockResolvedValueOnce(response)

    const { getStaffTimeliness } = await import('@/api/modules/chat-analysis-report')
    await expect(getStaffTimeliness('2026-08-01', 'day')).resolves.toEqual(response)
    expect(mockPost).toHaveBeenCalledWith('/chat-analysis/staff-timeliness', {
      report_date: '2026-08-01',
      time_slot: 'day',
      mode: undefined,
    })
  })

  it('passes the optional mode filter', async () => {
    mockPost.mockResolvedValueOnce({})

    const { getStaffTimeliness } = await import('@/api/modules/chat-analysis-report')
    await getStaffTimeliness('2026-08-01', 'day', 'shared')

    expect(mockPost).toHaveBeenCalledWith('/chat-analysis/staff-timeliness', {
      report_date: '2026-08-01',
      time_slot: 'day',
      mode: 'shared',
    })
  })

  it('module-status posts to the module-status endpoint', async () => {
    mockPost.mockResolvedValueOnce({ overview: true })
    const { getModuleStatus } = await import('@/api/modules/chat-analysis-report')
    await getModuleStatus('2026-08-01', 'day')
    expect(mockPost).toHaveBeenCalledWith('/chat-analysis/module-status', {
      report_date: '2026-08-01',
      time_slot: 'day',
    })
  })

  it('SLOT_OPTIONS includes the overnight (night) slot', async () => {
    const { SLOT_OPTIONS } = await import('@/api/modules/chat-analysis-report')
    expect(SLOT_OPTIONS).toContainEqual({ label: '凌晨 (00:00-09:00)', value: 'night' })
  })

  it('module-status accepts the night slot', async () => {
    mockPost.mockResolvedValueOnce({ overview: true })
    const { getModuleStatus } = await import('@/api/modules/chat-analysis-report')
    await getModuleStatus('2026-08-01', 'night')
    expect(mockPost).toHaveBeenCalledWith('/chat-analysis/module-status', {
      report_date: '2026-08-01',
      time_slot: 'night',
    })
  })
})
