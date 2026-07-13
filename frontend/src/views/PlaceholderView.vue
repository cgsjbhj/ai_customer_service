<script setup lang="ts">
import { useRoute } from 'vue-router'

const route = useRoute()
const title = (route.meta?.title as string) || route.path
</script>

<template>
  <div class="placeholder-view">
    <div class="placeholder-card">
      <div class="placeholder-icon">📄</div>
      <h2 class="placeholder-title">{{ title }}</h2>
      <p class="placeholder-desc">功能开发中，敬请期待</p>
    </div>
  </div>
</template>

<style scoped>
.placeholder-view {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 50vh;
}

.placeholder-card {
  text-align: center;
  padding: 48px 40px;
  background: #fff;
  border-radius: 16px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.04);
  max-width: 400px;
  width: 100%;
}

.placeholder-icon {
  font-size: 48px;
  margin-bottom: 16px;
  line-height: 1;
}

.placeholder-title {
  margin: 0 0 8px;
  font-size: 20px;
  font-weight: 600;
  color: #1f2937;
}

.placeholder-desc {
  margin: 0;
  font-size: 14px;
  color: #9ca3af;
}
</style>
