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

  it('requests group reply stats', async () => {
    const response = { items: [{ responder_wx_user_id: 'wx-a', staff_name: '张三', replied_room_count: 3, message_count: 42 }] }
    mockPost.mockResolvedValueOnce(response)

    const { getGroupReplyStats } = await import('@/api/modules/chat-analysis-report')
    await expect(getGroupReplyStats('2026-08-01', 'day')).resolves.toEqual(response)
    expect(mockPost).toHaveBeenCalledWith('/chat-analysis/group-reply-stats', {
      report_date: '2026-08-01',
      time_slot: 'day',
    })
  })

  it('requests report share link', async () => {
    mockPost.mockResolvedValueOnce({ share_url: 'https://cos.example.com/x.html', reused: false })

    const { shareReport } = await import('@/api/modules/chat-analysis-report')
    await shareReport('2026-08-01', 'evening')
    expect(mockPost).toHaveBeenCalledWith('/chat-analysis/share', {
      report_date: '2026-08-01',
      time_slot: 'evening',
    })
  })

  it('requests report share push', async () => {
    mockPost.mockResolvedValueOnce({ share_url: 'https://cos.example.com/x.html', reused: true })

    const { pushReportShare } = await import('@/api/modules/chat-analysis-report')
    await pushReportShare('2026-08-01', 'day')
    expect(mockPost).toHaveBeenCalledWith('/chat-analysis/share/push', {
      report_date: '2026-08-01',
      time_slot: 'day',
    })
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

describe('monthly timeout conversations API', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('requests monthly timeout conversations with report_month + pagination', async () => {
    const response = { items: [], page: 1, page_size: 20, total: 3 }
    mockPost.mockResolvedValueOnce(response)

    const { getMonthlyTimeoutConversations } = await import('@/api/modules/chat-analysis-report')
    await expect(getMonthlyTimeoutConversations({ report_month: '2026-08', page: 1, page_size: 20 })).resolves.toEqual(response)
    expect(mockPost).toHaveBeenCalledWith('/chat-analysis/monthly-timeout-conversations', {
      report_month: '2026-08',
      page: 1,
      page_size: 20,
    })
  })

  it('requests monthly timeout conversations export', async () => {
    const response = { filename: 'timeout_conversations_2026-08_day.xlsx', content_base64: 'aGk=' }
    mockPost.mockResolvedValueOnce(response)

    const { exportMonthlyTimeoutConversations } = await import('@/api/modules/chat-analysis-report')
    await expect(exportMonthlyTimeoutConversations({ report_month: '2026-08' })).resolves.toEqual(response)
    expect(mockPost).toHaveBeenCalledWith('/chat-analysis/monthly-timeout-conversations/export', {
      report_month: '2026-08',
    })
  })
})
