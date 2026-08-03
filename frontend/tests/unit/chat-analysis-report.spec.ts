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

  it('requests complete staff timeliness coverage data', async () => {
    const response = {
      coverage: {
        total_event_count: 4,
        assigned_staff_event_count: 1,
        unmatched_staff_event_count: 1,
        bot_event_count: 1,
        unanswered_event_count: 1,
      },
      departments: [],
      unassigned_department_staffs: [],
      unmatched_responders: [],
    }
    mockPost.mockResolvedValueOnce(response)

    const { getStaffTimeliness } = await import('@/api/modules/chat-analysis-report')
    await expect(getStaffTimeliness('2026-08-01', 'day')).resolves.toEqual(response)
    expect(mockPost).toHaveBeenCalledWith('/chat-analysis/staff-timeliness', {
      report_date: '2026-08-01',
      time_slot: 'day',
      department_id: undefined,
    })
  })

  it('passes the optional department filter', async () => {
    mockPost.mockResolvedValueOnce({})

    const { getStaffTimeliness } = await import('@/api/modules/chat-analysis-report')
    await getStaffTimeliness('2026-08-01', 'day', 12)

    expect(mockPost).toHaveBeenCalledWith('/chat-analysis/staff-timeliness', {
      report_date: '2026-08-01',
      time_slot: 'day',
      department_id: 12,
    })
  })
})
