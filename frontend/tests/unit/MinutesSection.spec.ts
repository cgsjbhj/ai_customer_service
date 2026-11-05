/**
 * MinutesSection 实施/回访纪要栏目单测
 *
 * 验证（spec: report-minutes「栏目展示（指标卡+汇总条+卡片流）」）：
 * 1. 指标卡四项（实施/回访/参与人数/零纪要人数）
 * 2. 蓝底提交情况汇总条：列出零纪要成员（姓名（组））
 * 3. 卡片流：类型标签 + 姓名（组）+ 基本信息要点 + 五段点评 + 折叠原文（NCollapse）
 * 4. dedup 条目标注「当日重复，已合并」；无点评条目（月报）不渲染点评块
 * 5. 空数据（data=null）渲染空态；导出按钮触发 module=minutes
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

const exportApi = vi.hoisted(() => ({ mockExport: vi.fn() }))

vi.mock('@/api/modules/chat-analysis-report', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/modules/chat-analysis-report')>()
  return { ...original, exportReportModule: exportApi.mockExport }
})

vi.mock('@/plugins/naive-ui', () => ({
  message: { success: vi.fn(), error: vi.fn() },
}))

import MinutesSection from '@/views/chat-analysis/sections/MinutesSection.vue'
import type { MinutesData } from '@/api/modules/chat-analysis-report'

const EXPORT_LOCATE = { report_date: '2026-11-04', time_slot: 'day' as const }

function makeData(withComment = true): MinutesData {
  return {
    stats: {
      impl_count: 2,
      visit_count: 1,
      member_count: 2,
      zero_submission_members: [
        { group_id: 1, group_name: '实施一组', staff_name: '李四', wx_user_id: 'wx_lisi' },
      ],
    },
    groups: [
      {
        group_id: 1,
        group_name: '实施一组',
        members: [
          {
            staff_name: '孟然',
            wx_user_id: 'wx_member',
            items: [
              {
                type: 'implementation',
                type_label: '实施纪要',
                source: 'wecom_group',
                base_info: '客户名：太原嘉多悦\n实施时间：2026年10月27日   第一天',
                today_work: '项目启动会；系统初始化配置培训',
                issues: '周转物货款合并结算问题',
                tomorrow_plan: '录入正式业务基础数据',
                comment: withComment
                  ? {
                      problem_solution: '筐子款与货款两套账分开管理',
                      today_work: '完成启动会与初始化培训',
                      boss_view: '老板关注减员增效',
                      anomaly: '',
                      tip: '跟进历史测试数据清理',
                    }
                  : null,
                room_name: '观麦实施服务群',
                msgtime: 1780000000000,
                staff_name: '孟然',
                dedup: true,
              },
            ],
          },
        ],
      },
    ],
  }
}

function mountSection(data: MinutesData | null, isMonthly = false) {
  return mount(MinutesSection, {
    props: { data, loading: false, isMonthly, exportLocate: EXPORT_LOCATE },
  })
}

describe('MinutesSection', () => {
  beforeEach(() => {
    exportApi.mockExport.mockReset()
    exportApi.mockExport.mockResolvedValue({ filename: 'chat_report_x.xlsx', content_base64: 'aGk=' })
  })

  it('renders four stat cards and summary bar with zero members', () => {
    const wrapper = mountSection(makeData())
    const stats = wrapper.findAll('.n-statistic')
    const labels = stats.map((s) => s.text())
    expect(labels.some((t) => t.includes('实施纪要数'))).toBe(true)
    expect(labels.some((t) => t.includes('回访纪要数'))).toBe(true)
    expect(labels.some((t) => t.includes('参与人数'))).toBe(true)
    expect(labels.some((t) => t.includes('当日零纪要人数'))).toBe(true)
    // 蓝底汇总条：已提交人数 + 零纪要成员（姓名（组））
    const summary = wrapper.find('.minutes-summary')
    expect(summary.exists()).toBe(true)
    expect(summary.text()).toContain('已提交 2 人')
    expect(summary.text()).toContain('李四（实施一组）')
  })

  it('renders card flow with tag, name(group), base info, comment blocks and original collapse', async () => {
    const wrapper = mountSection(makeData())
    const card = wrapper.find('.min-card')
    expect(card.exists()).toBe(true)
    expect(card.text()).toContain('实施纪要')
    expect(card.text()).toContain('孟然（实施一组）')
    expect(card.text()).toContain('当日重复，已合并')
    expect(card.text()).toContain('客户名：太原嘉多悦')
    // 五段点评（anomaly 空串不渲染 → 4 块）
    const rows = card.findAll('.mc-row')
    expect(rows.length).toBe(4)
    expect(card.text()).toContain('问题/方案')
    expect(card.text()).toContain('老板视角')
    // 折叠原文（NCollapse 渲染折叠头）
    expect(card.find('.min-original').exists()).toBe(true)
    expect(card.text()).toContain('纪要正文（原文逐字）')
  })

  it('monthly data without comment renders no comment rows', () => {
    const wrapper = mountSection(makeData(false), true)
    expect(wrapper.findAll('.mc-row').length).toBe(0)
    // 月报口径标签
    expect(wrapper.text()).toContain('零纪要人数')
    expect(wrapper.text()).toContain('当月纪要提交情况')
  })

  it('renders empty state when data is null', () => {
    const wrapper = mountSection(null)
    expect(wrapper.text()).toContain('暂无数据')
    expect(wrapper.find('.minutes-cards').exists()).toBe(false)
  })

  it('export button triggers module=minutes with locate params', async () => {
    const wrapper = mountSection(makeData())
    const btn = wrapper.findAll('button').find((b) => b.text().includes('导出'))
    expect(btn).toBeTruthy()
    await btn!.trigger('click')
    await flushPromises()
    expect(exportApi.mockExport).toHaveBeenCalledWith('minutes', EXPORT_LOCATE)
  })
})
