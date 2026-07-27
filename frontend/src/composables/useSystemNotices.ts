import { ref } from 'vue'
import type { Ref } from 'vue'
import type { MessagePair, SystemNotice } from '@/api/modules/conversation'

/**
 * 系统通知管理：承载欢迎语等单向客服通知，与 MessagePair 解耦。
 *
 * - 新建场景（messages 空）将 welcome 置入 notices
 * - 续聊场景（messages 非空）抑制 welcome
 * - 多次触发采用覆盖语义（重置为单条），不累加堆叠
 * - 切换会话时调用 resetNotices 清空, 避免旧会话欢迎语泄露到目标会话
 */
export function useSystemNotices(messages: Ref<MessagePair[]>) {
  const notices = ref<SystemNotice[]>([])

  function handleWelcome(welcome: string) {
    if (messages.value.length === 0) {
      notices.value = [{ kind: 'welcome', content: welcome, at: Date.now() }]
    }
  }

  // 切换会话时清空 notices, 避免旧会话欢迎语泄露到目标会话
  function resetNotices() {
    notices.value = []
  }

  return { notices, handleWelcome, resetNotices }
}
