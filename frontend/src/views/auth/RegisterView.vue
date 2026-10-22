<script setup lang="ts">
import { reactive, ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { NButton, NForm, NFormItem, NInput, useMessage } from 'naive-ui'
import type { FormInst, FormRules } from 'naive-ui'
import { register } from '@/api/modules/auth'

const router = useRouter()
const message = useMessage()

onMounted(() => {
  setTimeout(() => {
    const input = document.querySelector('input[placeholder="请输入用户名"]') as HTMLElement
    if (input) input.focus()
  }, 500)
})

const formRef = ref<FormInst | null>(null)
const form = reactive({
  username: '',
  nickname: '',
  password: '',
  confirmPassword: '',
  registration_code: '',
})
const submitting = ref(false)

const rules: FormRules = {
  username: [{ required: true, message: '请输入用户名', trigger: ['blur', 'input'] }],
  nickname: [{ required: true, message: '请输入昵称', trigger: ['blur', 'input'] }],
  password: [
    { required: true, message: '请输入密码', trigger: ['blur', 'input'] },
    { min: 6, message: '密码至少 6 位', trigger: ['blur', 'input'] },
  ],
  confirmPassword: [
    { required: true, message: '请再次输入密码', trigger: ['blur', 'input'] },
    {
      validator: (_rule: any, value: string) => value === form.password,
      message: '两次输入的密码不一致',
      trigger: ['blur', 'input'],
    },
  ],
  registration_code: [{ required: true, message: '请输入注册码', trigger: ['blur', 'input'] }],
}

async function handleSubmit(e: Event) {
  e.preventDefault()
  try {
    await formRef.value?.validate()
  } catch {
    message.error('请填写完整信息')
    return
  }
  submitting.value = true
  try {
    await register({
      username: form.username,
      nickname: form.nickname,
      password: form.password,
      registration_code: form.registration_code,
    })
    message.success('注册成功，请登录')
    await router.push('/login')
  } catch {
    // 业务错误已由 request 拦截器统一提示
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="view-account">
    <!-- 背景装饰 -->
    <div class="view-account-background">
      <div class="line line-1" />
      <div class="line line-2" />
      <div class="line line-3" />
      <div class="square square-1" />
      <div class="square square-2" />
      <div class="triangle" />
      <div class="wave wave-1" />
      <div class="wave wave-2" />
      <div class="wave wave-3" />
    </div>

    <!-- 注册卡片 -->
    <div class="view-account-container register-container">
      <div class="view-account-top">
        <div class="view-account-top-logo">🤖</div>
        <div class="view-account-top-desc">智能客服后台管理系统</div>
      </div>

      <div class="view-account-form">
        <div class="view-account-title-area">
          <h2 class="view-account-title">创建账号</h2>
          <div class="title-underline" />
        </div>
        <div class="login-welcome">注册一个新账号以开始使用</div>

        <n-form
          ref="formRef"
          label-placement="left"
          size="large"
          :model="form"
          :rules="rules"
          class="login-form"
        >
          <n-form-item path="username">
            <n-input v-model:value="form.username" placeholder="请输入用户名" clearable />
          </n-form-item>

          <n-form-item path="nickname">
            <n-input v-model:value="form.nickname" placeholder="请输入昵称" clearable />
          </n-form-item>

          <n-form-item path="password">
            <n-input
              v-model:value="form.password"
              type="password"
              show-password-on="click"
              placeholder="至少 6 位"
              clearable
            />
          </n-form-item>

          <n-form-item path="confirmPassword">
            <n-input
              v-model:value="form.confirmPassword"
              type="password"
              show-password-on="click"
              placeholder="请再次输入密码"
              clearable
            />
          </n-form-item>

          <n-form-item path="registration_code">
            <n-input v-model:value="form.registration_code" placeholder="请输入注册码" clearable />
          </n-form-item>

          <n-form-item>
            <n-button
              type="primary"
              size="large"
              :loading="submitting"
              block
              class="login-button"
              @click="handleSubmit"
            >
              注册
            </n-button>
          </n-form-item>

          <n-form-item class="default-color other-item">
            <div class="flex view-account-other">
              <span class="other-text">已有账号？</span>
              <router-link to="/login" class="register-link">去登录</router-link>
            </div>
          </n-form-item>
        </n-form>
      </div>
    </div>
  </div>
</template>

<style scoped>
.view-account {
  display: flex;
  flex-direction: column;
  height: 100vh;
  overflow: auto;
  background: linear-gradient(140deg, #e8f1fa, #c2d9ec, #a1c3e0, #80aed3);
  position: relative;
}

.view-account::before {
  content: '';
  position: absolute;
  inset: 0;
  background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='60' height='60'%3E%3Ccircle cx='10' cy='10' r='2' fill='rgba(45,140,240,0.1)'/%3E%3C/svg%3E");
  opacity: 0.6;
  z-index: 0;
}

.view-account::after {
  content: '';
  position: absolute;
  inset: 0;
  background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='100' height='100'%3E%3Crect x='50' y='50' width='10' height='10' transform='rotate(45 55 55)' fill='rgba(45,140,240,0.05)'/%3E%3C/svg%3E");
  opacity: 0.8;
  z-index: 0;
}

/* ---- 卡片容器 ---- */
.view-account-container {
  padding: 32px 40px 20px;
  max-width: 420px;
  min-width: 360px;
  width: 90%;
  margin: 0 auto;
  background: rgba(255, 255, 255, 0.95);
  border-radius: 12px;
  box-shadow: 0 15px 35px rgba(0, 0, 0, 0.1);
  margin-top: 8vh;
  position: relative;
  z-index: 1;
  backdrop-filter: blur(10px);
  border: 1px solid rgba(255, 255, 255, 0.18);
  transition: all var(--motion-duration-slow) var(--motion-ease);
}

.view-account-container:hover {
  box-shadow: 0 20px 40px rgba(0, 0, 0, 0.15);
  transform: translateY(-3px);
}

/* ---- 顶部 ---- */
.view-account-top {
  padding: 10px 0;
  text-align: center;
}

.view-account-top-logo {
  font-size: 48px;
  margin-bottom: 8px;
  line-height: 1;
}

.view-account-top-desc {
  font-size: 14px;
  color: #606266;
}

/* ---- 标题 ---- */
.view-account-title-area {
  text-align: center;
  margin-top: 16px;
}

.view-account-title {
  font-size: 22px;
  font-weight: 500;
  color: #333;
  margin-bottom: 12px;
}

.title-underline {
  width: 40px;
  height: 2px;
  background: linear-gradient(to right, #2d8cf0, #0081ff);
  border-radius: 2px;
  margin: 0 auto;
}

.login-welcome {
  text-align: center;
  font-size: 14px;
  color: #606266;
  margin: 20px 0 28px;
}

/* ---- 表单 ---- */
.login-form {
  padding: 0;
}

.login-form :deep(.n-form-item-feedback-wrapper) {
  min-height: 18px;
}

.login-form :deep(.n-input) {
  border-radius: 4px;
}

.login-form :deep(.n-input__input-el) {
  padding-left: 5px;
}

.login-form :deep(.n-input-wrapper) {
  transition: all var(--motion-duration-slow) var(--motion-ease);
}

.login-form :deep(.n-input:hover .n-input-wrapper) {
  box-shadow: 0 0 0 1px rgba(45, 140, 240, 0.2);
}

/* ---- 注册按钮 ---- */
.login-button {
  margin-top: 10px;
  height: 42px;
  font-size: 16px;
  border-radius: 4px;
  transition: all var(--motion-duration-slow) var(--motion-ease);
}

.login-button:hover {
  transform: translateY(-1px);
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.09);
}

/* ---- 其他 ---- */
.default-color {
  color: #515a6e;
}

.other-item {
  margin-bottom: 0;
}

.view-account-other {
  display: flex;
  align-items: center;
  width: 100%;
  justify-content: center;
  gap: 4px;
}

.other-text {
  font-size: 13px;
  color: #909399;
}

.register-link {
  color: #2d8cf0;
  font-size: 13px;
  text-decoration: none;
  transition: color var(--motion-duration-slow) var(--motion-ease);
}

.register-link:hover {
  color: #57a3f3;
  text-decoration: underline;
}

/* ================================================================
   背景装饰动画
   ================================================================ */
.view-account-background {
  position: absolute;
  width: 100%;
  height: 100%;
  top: 0;
  left: 0;
  overflow: hidden;
  pointer-events: none;
  z-index: 0;
}

.line {
  position: absolute;
  background: linear-gradient(90deg, rgba(45, 140, 240, 0.2), rgba(0, 129, 255, 0.1));
}

.line-1 {
  width: 300px;
  height: 2px;
  top: 15%;
  right: 5%;
  transform: rotate(-30deg);
  animation: pulse 8s ease-in-out infinite;
}

.line-2 {
  width: 200px;
  height: 2px;
  bottom: 20%;
  left: 10%;
  transform: rotate(45deg);
  animation: pulse 6s ease-in-out infinite 1s;
}

.line-3 {
  width: 150px;
  height: 2px;
  top: 40%;
  left: 5%;
  transform: rotate(-15deg);
  animation: pulse 7s ease-in-out infinite 2s;
}

.square {
  position: absolute;
}

.square-1 {
  width: 80px;
  height: 80px;
  top: 10%;
  left: 15%;
  background: linear-gradient(45deg, rgba(45, 140, 240, 0.15), rgba(0, 129, 255, 0.05));
  transform: rotate(30deg);
  animation: rotate 15s linear infinite;
}

.square-2 {
  width: 60px;
  height: 60px;
  bottom: 15%;
  right: 10%;
  border: 2px solid rgba(45, 140, 240, 0.1);
  background: transparent;
  animation: rotate 12s linear infinite reverse;
}

.triangle {
  position: absolute;
  bottom: 30%;
  right: 20%;
  width: 0;
  height: 0;
  border-left: 50px solid transparent;
  border-right: 50px solid transparent;
  border-bottom: 80px solid rgba(45, 140, 240, 0.08);
  animation: float 10s ease-in-out infinite;
}

.wave {
  position: absolute;
  bottom: 0;
  left: 0;
  width: 100%;
  opacity: 0.3;
}

.wave-1 {
  height: 120px;
  background: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1440 320'%3E%3Cpath fill='rgba(45,140,240,0.2)' d='M0,320C0,240 40,160 80,160C120,160 160,240 200,240C240,240 280,160 320,160C360,160 400,240 440,240C480,240 520,160 560,160C600,160 640,240 680,240C720,240 760,160 800,160C840,160 880,240 920,240C960,240 1000,160 1040,160C1080,160 1120,240 1160,240C1200,240 1240,160 1280,160C1320,160 1360,240 1400,240C1440,240 1440,160 1440,160L1440,320L0,320Z'/%3E%3C/svg%3E");
  background-size: 100% 120px;
  animation: waveMove 15s ease-in-out infinite;
  transform: rotate(-2deg);
}

.wave-2 {
  height: 100px;
  background: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1440 320'%3E%3Cpath fill='rgba(45,140,240,0.15)' d='M0,320C0,240 60,180 120,180C180,180 240,240 300,240C360,240 420,180 480,180C540,180 600,240 660,240C720,240 780,180 840,180C900,180 960,240 1020,240C1080,240 1140,180 1200,180C1260,180 1320,240 1380,240C1440,240 1440,180 1440,180L1440,320L0,320Z'/%3E%3C/svg%3E");
  background-size: 100% 100px;
  animation: waveMove 18s ease-in-out infinite;
  animation-delay: -5s;
  transform: rotate(-1deg);
}

.wave-3 {
  height: 80px;
  background: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1440 320'%3E%3Cpath fill='rgba(45,140,240,0.1)' d='M0,320C0,260 30,200 60,200C90,200 120,260 150,260C180,260 210,200 240,200C270,200 300,260 330,260C360,260 390,200 420,200C450,200 480,260 510,260C540,260 570,200 600,200C630,200 660,260 690,260C720,260 750,200 780,200C810,200 840,260 870,260C900,260 930,200 960,200C990,200 1020,260 1050,260C1080,260 1110,200 1140,200C1170,200 1200,260 1230,260C1260,260 1290,200 1320,200C1350,200 1380,260 1410,260C1440,260 1440,200 1440,200L1440,320L0,320Z'/%3E%3C/svg%3E");
  background-size: 100% 80px;
  animation: waveMove 20s ease-in-out infinite;
  animation-delay: -2s;
}

@keyframes pulse {
  0% {
    opacity: 0.3;
  }
  50% {
    opacity: 0.7;
  }
  100% {
    opacity: 0.3;
  }
}

@keyframes rotate {
  0% {
    transform: rotate(0deg);
  }
  100% {
    transform: rotate(360deg);
  }
}

@keyframes float {
  0% {
    transform: translateY(0);
  }
  50% {
    transform: translateY(-15px);
  }
  100% {
    transform: translateY(0);
  }
}

@keyframes waveMove {
  0% {
    background-position-x: 0;
  }
  50% {
    background-position-x: 720px;
  }
  100% {
    background-position-x: 1440px;
  }
}

/* ================================================================
   响应式
   ================================================================ */
@media (min-width: 768px) {
  .view-account {
    background-image: radial-gradient(
      circle at 10% 20%,
      rgba(100, 149, 237, 0.25) 0%,
      rgba(65, 105, 225, 0.2) 40%,
      rgba(30, 144, 255, 0.1) 90%
    );
  }
  .view-account-container {
    margin-top: 10vh;
  }
}

@media (max-height: 650px) {
  .view-account-container {
    margin-top: 3vh;
  }
}
</style>
