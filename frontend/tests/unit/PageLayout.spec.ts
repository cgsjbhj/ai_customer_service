/**
 * PageLayout 滚动布局组件单测
 *
 * 验证（spec: frontend-page-scroll-layout）：
 * 1. header/footer 均为可选：无该 slot 时不渲染对应容器
 * 2. header/footer 提供时渲染对应 slot 内容
 * 3. 默认 slot 内容渲染进 body
 * 4. 根元素高度默认 calc(100vh - 104px)，支持 height prop 覆盖
 */
import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import PageLayout from '@/components/common/PageLayout.vue'

describe('PageLayout', () => {
  it('无 header/footer slot 时仅渲染 body', () => {
    const wrapper = mount(PageLayout, {
      slots: { default: '<p class="body-content">正文</p>' },
    })
    expect(wrapper.find('.page-layout__header').exists()).toBe(false)
    expect(wrapper.find('.page-layout__footer').exists()).toBe(false)
    expect(wrapper.find('.page-layout__body .body-content').text()).toBe('正文')
  })

  it('渲染 header / default / footer 三个 slot', () => {
    const wrapper = mount(PageLayout, {
      slots: {
        header: '<p class="hdr">筛选区</p>',
        default: '<p class="body-content">表格区</p>',
        footer: '<p class="ftr">分页区</p>',
      },
    })
    expect(wrapper.find('.page-layout__header .hdr').text()).toBe('筛选区')
    expect(wrapper.find('.page-layout__body .body-content').text()).toBe('表格区')
    expect(wrapper.find('.page-layout__footer .ftr').text()).toBe('分页区')
  })

  it('默认高度为 calc(100vh - 104px)，height prop 可覆盖', () => {
    const defaultWrapper = mount(PageLayout, { slots: { default: '<p>x</p>' } })
    expect(defaultWrapper.attributes('style')).toContain('calc(100vh - 104px)')

    const customWrapper = mount(PageLayout, {
      props: { height: '600px' },
      slots: { default: '<p>x</p>' },
    })
    expect(customWrapper.attributes('style')).toContain('height: 600px')
  })
})
