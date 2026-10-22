<script setup lang="ts">
import { computed } from 'vue'
import { zhCN, dateZhCN } from 'naive-ui'

// 主色 #2d8cf0 及其亮化色
const appTheme = '#2d8cf0'

function lighten(hex: string, amount: number): string {
  const num = parseInt(hex.slice(1), 16)
  const r = Math.min(255, (num >> 16) + amount)
  const g = Math.min(255, ((num >> 8) & 0xff) + amount)
  const b = Math.min(255, (num & 0xff) + amount)
  return `#${((r << 16) | (g << 8) | b).toString(16).padStart(6, '0')}`
}

const themeOverrides = computed(() => ({
  common: {
    primaryColor: appTheme,
    primaryColorHover: lighten(appTheme, 6),
    primaryColorPressed: lighten(appTheme, 6),
    primaryColorSuppl: appTheme,
  },
  LoadingBar: {
    colorLoading: appTheme,
  },
}))
</script>

<template>
  <n-config-provider :locale="zhCN" :date-locale="dateZhCN" :theme-overrides="themeOverrides">
    <n-loading-bar-provider>
      <n-dialog-provider>
        <n-notification-provider>
          <n-message-provider>
            <!-- 不在此处包路由过渡：App 级出口渲染的是整个 DefaultLayout，key 变化会整体重建布局
                 （侧栏/菜单展开状态丢失）。页面过渡在 DefaultLayout 内容区（只包叶子页面）。 -->
            <router-view />
          </n-message-provider>
        </n-notification-provider>
      </n-dialog-provider>
    </n-loading-bar-provider>
  </n-config-provider>
</template>

<style>
*,
*::before,
*::after {
  margin: 0;
  padding: 0;
  box-sizing: border-box;
}
body {
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
}
</style>
