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

  it('requests the requirement list and the restored demand analysis', async () => {
    const response = {
      groups: [{ group_name: 'AI组', items: [] }],
      summary: { group_count: 1, item_count: 0, p1_count: 0, customer_count: 0 },
    }
    mockPost.mockResolvedValueOnce(response)

    const { getRequirements } = await import('@/api/modules/chat-analysis-report')
    await expect(getRequirements('2026-08-01', 'day')).resolves.toEqual(response)
    expect(mockPost).toHaveBeenCalledWith('/chat-analysis/requirements', {
      report_date: '2026-08-01',
      time_slot: 'day',
    })

    // 诉求内容分析（2026-09 恢复）：组别分组 + 辅助摘要
    const demandResponse = {
      groups: [{ group_name: 'AI组', items: [] }],
      topics: [],
      top_questions: [],
      summary: { group_count: 1, item_count: 0, category_counts: {}, unbound_count: 0 },
    }
    mockPost.mockResolvedValueOnce(demandResponse)
    const { getDemand } = await import('@/api/modules/chat-analysis-report')
    await expect(getDemand('2026-08-01', 'day')).resolves.toEqual(demandResponse)
    expect(mockPost).toHaveBeenCalledWith('/chat-analysis/demand', {
      report_date: '2026-08-01',
      time_slot: 'day',
    })
  })
})

describe('timeout conversations API', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('passes server-side filter params (keyword/responder/status) with pagination', async () => {
    const response = { items: [], page: 1, page_size: 20, total: 3 }
    mockPost.mockResolvedValueOnce(response)

    const { getTimeoutConversations } = await import('@/api/modules/chat-analysis-report')
    await expect(
      getTimeoutConversations({
        report_date: '2026-08-01', time_slot: 'day',
        page: 2, page_size: 20,
        keyword: '厦门好壶气', responder: '彭丽', status: 'unanswered',
      }),
    ).resolves.toEqual(response)
    expect(mockPost).toHaveBeenCalledWith('/chat-analysis/timeout-conversations', {
      report_date: '2026-08-01',
      time_slot: 'day',
      page: 2,
      page_size: 20,
      keyword: '厦门好壶气',
      responder: '彭丽',
      status: 'unanswered',
    })
  })

  it('requests monthly timeout conversations with report_month + filters', async () => {
    const response = { items: [], page: 1, page_size: 20, total: 3 }
    mockPost.mockResolvedValueOnce(response)

    const { getMonthlyTimeoutConversations } = await import('@/api/modules/chat-analysis-report')
    await expect(
      getMonthlyTimeoutConversations({ report_month: '2026-08', page: 1, page_size: 20, keyword: '楚禾鲜' }),
    ).resolves.toEqual(response)
    expect(mockPost).toHaveBeenCalledWith('/chat-analysis/monthly-timeout-conversations', {
      report_month: '2026-08',
      page: 1,
      page_size: 20,
      keyword: '楚禾鲜',
    })
  })
})

describe('unified report export API', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('exports a single module with report location (daily)', async () => {
    const response = { filename: 'chat_report_2026-08-01_白天_需求分析清单.xlsx', content_base64: 'aGk=' }
    mockPost.mockResolvedValueOnce(response)

    const { exportReportModule } = await import('@/api/modules/chat-analysis-report')
    await expect(
      exportReportModule('requirement', { report_date: '2026-08-01', time_slot: 'day' }),
    ).resolves.toEqual(response)
    expect(mockPost).toHaveBeenCalledWith('/chat-analysis/export', {
      module: 'requirement',
      report_date: '2026-08-01',
      time_slot: 'day',
    })
  })

  it('exports all modules with month location (monthly)', async () => {
    const response = { filename: 'chat_report_2026-08_月报_全量导出.xlsx', content_base64: 'aGk=' }
    mockPost.mockResolvedValueOnce(response)

    const { exportReportModule } = await import('@/api/modules/chat-analysis-report')
    await expect(
      exportReportModule('all', { report_month: '2026-08' }),
    ).resolves.toEqual(response)
    expect(mockPost).toHaveBeenCalledWith('/chat-analysis/export', {
      module: 'all',
      report_month: '2026-08',
    })
  })

  it('passes section filter params (export what you see)', async () => {
    mockPost.mockResolvedValueOnce({ filename: 'x.xlsx', content_base64: '' })

    const { exportReportModule } = await import('@/api/modules/chat-analysis-report')
    await exportReportModule('timeout', {
      report_date: '2026-08-01', time_slot: 'day',
      keyword: '客户A', responder: '彭丽', status: 'timeout',
    })
    expect(mockPost).toHaveBeenCalledWith('/chat-analysis/export', {
      module: 'timeout',
      report_date: '2026-08-01',
      time_slot: 'day',
      keyword: '客户A',
      responder: '彭丽',
      status: 'timeout',
    })
  })
})
