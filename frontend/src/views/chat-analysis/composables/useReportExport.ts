import { ref } from 'vue'
import { message } from '@/plugins/naive-ui'
import {
  exportReportModule,
  type ExportModule,
  type ReportExportParams,
} from '@/api/modules/chat-analysis-report'

/**
 * 报告统一导出：调用 /chat-analysis/export 获取 base64 xlsx，
 * 解码为 Blob 后触发浏览器下载（复刻既有超时清单导出的下载范式）。
 *
 * 筛选参数由各栏目按当前筛选状态传入（导出所见即所得）；
 * 错误提示由 axios 拦截器统一弹出，这里不再重复 catch。
 */

/** base64 xlsx → Blob → 临时 <a download> 触发浏览器下载 */
export function downloadBase64File(filename: string, contentBase64: string): void {
  const bin = atob(contentBase64)
  const bytes = new Uint8Array(bin.length)
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i)
  const blob = new Blob([bytes], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

export function useReportExport() {
  const exporting = ref(false)

  /** 导出指定栏目（module=all 为多 sheet 全量导出） */
  async function exportModule(module: ExportModule, params: ReportExportParams): Promise<void> {
    exporting.value = true
    try {
      const res = await exportReportModule(module, params)
      downloadBase64File(res.filename, res.content_base64)
      message.success(`已开始下载：${res.filename}`)
    } finally {
      exporting.value = false
    }
  }

  return { exporting, exportModule }
}
