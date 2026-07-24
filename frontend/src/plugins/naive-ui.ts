import type { App } from 'vue'
import {
  createDiscreteApi,
  NButton,
  NConfigProvider,
  NDialogProvider,
  NLoadingBarProvider,
  NMessageProvider,
  NNotificationProvider,
} from 'naive-ui'

// 按需引入：仅注册工程实际使用的组件，避免引入全量 naive-ui
// 业务组件直接使用 <n-xxx />，无需各自 import
export function setupNaiveUi(app: App): void {
  app.component('NButton', NButton)
  app.component('NConfigProvider', NConfigProvider)
  app.component('NMessageProvider', NMessageProvider)
  app.component('NDialogProvider', NDialogProvider)
  app.component('NNotificationProvider', NNotificationProvider)
  app.component('NLoadingBarProvider', NLoadingBarProvider)
}

// 离散 API：供非组件上下文（如 axios 拦截器）直接调用
const { message, dialog, notification, loadingBar } = createDiscreteApi([
  'message',
  'dialog',
  'notification',
  'loadingBar',
])

export { message, dialog, notification, loadingBar }
