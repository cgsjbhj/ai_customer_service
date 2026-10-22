<script setup lang="ts"></script>

<template>
  <div class="home-view">
    <div class="welcome-card motion-stagger">
      <div class="welcome-icon">🚀</div>
      <h1 class="welcome-title">欢迎使用智能客服后台管理系统</h1>
      <p class="welcome-desc">选择左侧菜单开始管理</p>
    </div>
  </div>
</template>

<style scoped>
.home-view {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 60vh;
}

.welcome-card {
  text-align: center;
  padding: 48px 40px;
  background: #fff;
  border-radius: 16px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.04);
  max-width: 480px;
  width: 100%;
}

.welcome-icon {
  font-size: 56px;
  margin-bottom: 20px;
  line-height: 1;
}

.welcome-title {
  margin: 0 0 12px;
  font-size: 22px;
  font-weight: 600;
  color: #1f2937;
}

.welcome-desc {
  margin: 0;
  font-size: 15px;
  color: #9ca3af;
}
</style>
