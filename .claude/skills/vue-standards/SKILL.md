# Vue 代码规范

## 触发条件
当用户请求编写、审查或修改 Vue 前端代码时，自动应用此规范。

---

## 1. 代码风格

### 1.1 命名规范

```typescript
// 组件文件名: PascalCase（单文件组件）或 kebab-case（约定）
UserProfile.vue
user-profile.vue

// 组件名: PascalCase
app.component("UserProfile", UserProfile);

// Props/Events: camelCase（JS 中）/ kebab-case（模板中）
// Props 定义
const props = defineProps<{
  userId: number;
  userName: string;
  isActive?: boolean;
}>();

// 模板中使用 kebab-case
<UserProfile :user-id="1" user-name="John" />

// 事件名: camelCase（emit）/ kebab-case（模板）
const emit = defineEmits<{
  (e: "updateUser", user: User): void;
  (e: "deleteUser", userId: number): void;
}>();

// 模板中
<UserProfile @update-user="handleUpdate" @delete-user="handleDelete" />

// 变量/函数: camelCase
const userName = ref("John");
function getUserInfo() {}

// 常量: UPPER_SNAKE_CASE
const MAX_RETRY_COUNT = 3;
const API_BASE_URL = "/api/v1";

// 组合式函数 (Composables): use 前缀
function useUserList() {}
function useOrderForm() {}

// 指令: camelCase（注册）/ v-kebab-case（模板）
app.directive("focusOnMount", {});
// <input v-focus-on-mount />
```

### 1.2 格式化

```bash
# 使用 ESLint + Prettier
npx eslint . --fix
npx prettier --write .
```

推荐 `.prettierrc` 配置：

```json
{
  "semi": true,
  "singleQuote": false,
  "tabWidth": 2,
  "trailingComma": "all",
  "printWidth": 100,
  "endOfLine": "lf",
  "vueIndentScriptAndStyle": false
}
```

### 1.3 Vue 3 特性优先

```vue
<!-- 使用 <script setup> 语法糖（推荐） -->
<script setup lang="ts">
import { ref, computed, watch, onMounted } from "vue";

// 响应式数据
const count = ref(0);
const user = reactive({ name: "John", age: 25 });

// 计算属性
const doubleCount = computed(() => count.value * 2);

// 侦听器
watch(
  () => user.name,
  (newName) => {
    console.log(`Name changed to ${newName}`);
  },
);

// 生命周期
onMounted(() => {
  fetchUserData();
});
</script>
```

---

## 2. 组件设计

### 2.1 组件结构 (SFC 顺序)

```vue
<!-- 1. <template> 在最前 -->
<template>
  <div class="user-profile">
    <h2>{{ user.name }}</h2>
    <p>{{ user.email }}</p>
  </div>
</template>

<!-- 2. <script> 在中间 -->
<script setup lang="ts">
// 2.1 类型导入
import type { PropType } from "vue";

// 2.2 组合式函数导入
import { useUserList } from "@/composables/useUserList";

// 2.3 组件导入
import UserCard from "./UserCard.vue";

// 2.4 工具函数导入
import { formatDate } from "@/utils/date";

// 2.5 Props 定义
const props = withDefaults(
  defineProps<{
    userId: number;
    showAvatar?: boolean;
  }>(),
  {
    showAvatar: true,
  },
);

// 2.6 Emits 定义
const emit = defineEmits<{
  (e: "update", user: User): void;
  (e: "delete"): void;
}>();

// 2.7 组合式函数调用
const { users, loading, fetchUsers } = useUserList();

// 2.8 响应式数据
const localState = ref<string>("");

// 2.9 计算属性
const filteredUsers = computed(() => users.value.filter((u) => u.isActive));

// 2.10 侦听器
watch(
  () => props.userId,
  (newId) => fetchUsers(newId),
  { immediate: true },
);

// 2.11 方法定义
function handleSubmit() {
  emit("update", { ...formData });
}

// 2.12 生命周期钩子
onMounted(() => {
  fetchUsers();
});

// 2.13 暴露给父组件的方法/数据
defineExpose({
  refresh: fetchUsers,
});
</script>

<!-- 3. <style> 在最后，默认 scoped -->
<style scoped>
.user-profile {
  padding: 16px;
}
</style>
```

### 2.2 Props 规范

```typescript
// ✅ 使用 TypeScript 泛型定义 Props
const props = defineProps<{
  userId: number;
  userName: string;
  status?: "active" | "inactive"; // 可选 + 联合类型
  items?: ReadonlyArray<Item>; // 只读数组
}>();

// ✅ 使用 withDefaults 设置默认值
const props = withDefaults(
  defineProps<{
    pageSize?: number;
    showHeader?: boolean;
  }>(),
  {
    pageSize: 10,
    showHeader: true,
  },
);

// ❌ 避免 Props 默认值为对象/数组（需用函数）
withDefaults(
  defineProps<{
    filters?: Record<string, string>;
  }>(),
  {
    filters: () => ({}), // ✅ 使用工厂函数
  },
);

// ✅ 使用 defineModel (Vue 3.4+)
const modelValue = defineModel<string>({ required: true });
const pageSize = defineModel<number>("pageSize", { default: 10 });
```

### 2.3 Emits 规范

```typescript
// ✅ 明确声明所有 emit 事件
const emit = defineEmits<{
  (e: "update:modelValue", value: string): void;
  (e: "submit", formData: FormData): void;
  (e: "delete", id: number): void;
}>();

// ✅ 事件名使用 camelCase 定义，模板中 kebab-case
emit("update:modelValue", newValue);
emit("submit", formData);
```

### 2.4 组件通信模式

```typescript
// ✅ Props down, Events up（父子通信）
// Parent
<ChildComponent :data="parentData" @change="handleChange" />

// ✅ Provide/Inject（跨层级通信，非父子）
// Provider
provide("userService", userService);
// 或使用 Symbol key
const USER_SERVICE_KEY: InjectionKey<UserService> = Symbol();
provide(USER_SERVICE_KEY, userService);

// Consumer
const userService = inject(USER_SERVICE_KEY);
if (!userService) throw new Error("UserService not provided");

// ✅ Pinia 状态管理（全局状态）
import { useUserStore } from "@/stores/userStore";
const userStore = useUserStore();
```

---

## 3. 组合式函数 (Composables)

### 3.1 Composable 设计规范

```typescript
// composables/useUserList.ts
import { ref, computed, onMounted } from "vue";
import type { Ref } from "vue";

// 返回类型接口
interface UseUserListReturn {
  users: Ref<User[]>;
  loading: Ref<boolean>;
  error: Ref<string | null>;
  totalCount: Ref<number>;
  fetchUsers: () => Promise<void>;
  refresh: () => Promise<void>;
}

// ✅ 命名以 use 开头
export function useUserList(autoFetch = true): UseUserListReturn {
  const users = ref<User[]>([]);
  const loading = ref(false);
  const error = ref<string | null>(null);
  const totalCount = computed(() => users.value.length);

  async function fetchUsers() {
    loading.value = true;
    error.value = null;
    try {
      users.value = await api.getUsers();
    } catch (err) {
      error.value = err instanceof Error ? err.message : "Unknown error";
    } finally {
      loading.value = false;
    }
  }

  async function refresh() {
    await fetchUsers();
  }

  if (autoFetch) {
    onMounted(fetchUsers);
  }

  return {
    users,
    loading,
    error,
    totalCount,
    fetchUsers,
    refresh,
  };
}
```

### 3.2 Composable 使用原则

```typescript
// ✅ 在 setup 中调用（不在循环/条件中）
const { users, loading } = useUserList();

// ✅ 组合多个 Composable
function useUserPage() {
  const { users, loading, fetchUsers } = useUserList();
  const { pagination, changePage } = usePagination({ pageSize: 10 });
  const { filters, applyFilters } = useFilters<UserFilter>();

  watch([pagination.currentPage, filters], () => {
    fetchUsers();
  });

  return { users, loading, pagination, filters, changePage, applyFilters };
}

// ✅ 接受 ref 参数以实现响应式联动
function useFilteredUsers(users: Ref<User[]>, keyword: Ref<string>) {
  return computed(() =>
    users.value.filter(
      (u) => u.name.includes(keyword.value) || u.email.includes(keyword.value),
    ),
  );
}
```

---

## 4. 状态管理 (Pinia)

### 4.1 Store 定义

```typescript
// stores/userStore.ts
import { defineStore } from "pinia";
import { ref, computed } from "vue";

export const useUserStore = defineStore("user", () => {
  // State
  const users = ref<User[]>([]);
  const currentUser = ref<User | null>(null);
  const loading = ref(false);

  // Getters
  const activeUsers = computed(() => users.value.filter((u) => u.isActive));
  const userById = computed(() => {
    const map = new Map(users.value.map((u) => [u.id, u]));
    return (id: number) => map.get(id);
  });

  // Actions
  async function fetchUsers() {
    loading.value = true;
    try {
      users.value = await userService.getAll();
    } finally {
      loading.value = false;
    }
  }

  async function createUser(input: CreateUserInput) {
    const user = await userService.create(input);
    users.value.push(user);
    return user;
  }

  function removeUser(id: number) {
    users.value = users.value.filter((u) => u.id !== id);
  }

  return {
    users,
    currentUser,
    loading,
    activeUsers,
    userById,
    fetchUsers,
    createUser,
    removeUser,
  };
});
```

---

## 5. 路由管理

### 5.1 路由定义

```typescript
// router/index.ts
import { createRouter, createWebHistory } from "vue-router";
import type { RouteRecordRaw } from "vue-router";

// ✅ 路由懒加载
const routes: RouteRecordRaw[] = [
  {
    path: "/",
    name: "Home",
    component: () => import("@/views/HomeView.vue"),
  },
  {
    path: "/users",
    name: "UserList",
    component: () => import("@/views/users/UserListView.vue"),
    meta: { requiresAuth: true },
    children: [
      {
        path: ":id",
        name: "UserDetail",
        component: () => import("@/views/users/UserDetailView.vue"),
        props: true, // 将路由参数作为 props 传入
      },
    ],
  },
];

const router = createRouter({
  history: createWebHistory(),
  routes,
});

// ✅ 路由守卫
router.beforeEach((to, from) => {
  if (to.meta.requiresAuth && !isAuthenticated()) {
    return { name: "Login", query: { redirect: to.fullPath } };
  }
});
```

---

## 6. TypeScript 集成

### 6.1 类型定义

```typescript
// types/user.ts
export interface User {
  id: number;
  name: string;
  email: string;
  role: "admin" | "user" | "guest";
  isActive: boolean;
  createdAt: string; // ISO 8601
}

export interface CreateUserInput {
  name: string;
  email: string;
  role: User["role"];
}

// API 响应类型
export interface ApiResponse<T> {
  code: number;
  message: string;
  data: T;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  pageSize: number;
}
```

### 6.2 API 层封装

```typescript
// api/user.ts
import { http } from "@/utils/http";
import type { User, CreateUserInput, ApiResponse, PaginatedResponse } from "@/types";

export const userApi = {
  async getAll(): Promise<User[]> {
    const { data } = await http.get<ApiResponse<User[]>>("/api/users");
    return data.data;
  },

  async getById(id: number): Promise<User> {
    const { data } = await http.get<ApiResponse<User>>(`/api/users/${id}`);
    return data.data;
  },

  async create(input: CreateUserInput): Promise<User> {
    const { data } = await http.post<ApiResponse<User>>("/api/users", input);
    return data.data;
  },

  async update(id: number, input: Partial<User>): Promise<User> {
    const { data } = await http.put<ApiResponse<User>>(`/api/users/${id}`, input);
    return data.data;
  },

  async delete(id: number): Promise<void> {
    await http.delete(`/api/users/${id}`);
  },
};
```

---

## 7. 模板规范

### 7.1 模板最佳实践

```vue
<template>
  <!-- ✅ 使用 v-if/v-else-if/v-else 而非多个 v-if -->
  <div v-if="status === 'loading'">Loading...</div>
  <div v-else-if="status === 'error'">{{ errorMessage }}</div>
  <div v-else>
    <UserCard v-for="user in filteredUsers" :key="user.id" :user="user" />
  </div>

  <!-- ✅ 使用 v-show 处理频繁切换的元素 -->
  <Modal v-show="isModalOpen" @close="isModalOpen = false">
    <template #header>用户详情</template>
    <template #default>
      <UserForm :user="selectedUser" @submit="handleSubmit" />
    </template>
  </Modal>

  <!-- ✅ 复杂表达式提取为 computed -->
  <!-- ❌ 模板中写复杂逻辑 -->
  <div>{{ users.filter(u => u.isActive).map(u => u.name).join(', ') }}</div>
  <!-- ✅ 使用 computed -->
  <div>{{ activeUserNames }}</div>
</template>

<script setup lang="ts">
const activeUserNames = computed(() =>
  users.value
    .filter((u) => u.isActive)
    .map((u) => u.name)
    .join(", "),
);
</script>
```

### 7.2 列表渲染

```vue
<template>
  <!-- ✅ key 必须使用唯一标识，禁止使用 index -->
  <div v-for="user in users" :key="user.id">
    {{ user.name }}
  </div>

  <!-- ❌ 禁止使用 index 作为 key -->
  <div v-for="(user, index) in users" :key="index">
    {{ user.name }}
  </div>

  <!-- ✅ 列表为空时显示占位 -->
  <template v-if="users.length">
    <UserCard v-for="user in users" :key="user.id" :user="user" />
  </template>
  <EmptyState v-else description="暂无用户数据" />
</template>
```

---

## 8. 性能优化

### 8.1 常见优化手段

```typescript
// ✅ 使用 shallowRef 处理大对象（避免深度响应式）
const largeList = shallowRef<Item[]>([]);

// ✅ 使用 markRaw 标记不需要响应式的对象
import { markRaw } from "vue";
const staticConfig = markRaw(loadConfig());

// ✅ 使用 v-memo 缓存子树（Vue 3.2+）
// <div v-memo="[item.id]">...</div>

// ✅ 使用 defineAsyncComponent 异步加载组件
import { defineAsyncComponent } from "vue";
const HeavyChart = defineAsyncComponent(() => import("./HeavyChart.vue"));

// ✅ 使用 keep-alive 缓存组件
// <router-view v-slot="{ Component }">
//   <keep-alive :include="cachedViews">
//     <component :is="Component" />
//   </keep-alive>
// </router-view>

// ✅ 图片懒加载
// <img v-lazy="imageUrl" />
```

---

## 9. 测试规范

### 9.1 组件测试 (Vitest + Vue Test Utils)

```typescript
import { mount } from "@vue/test-utils";
import { describe, it, expect, vi } from "vitest";
import UserProfile from "@/components/UserProfile.vue";

describe("UserProfile", () => {
  it("renders user name correctly", () => {
    const wrapper = mount(UserProfile, {
      props: {
        userId: 1,
        userName: "John",
        isActive: true,
      },
    });

    expect(wrapper.text()).toContain("John");
  });

  it("emits delete event when button clicked", async () => {
    const wrapper = mount(UserProfile, {
      props: { userId: 1, userName: "John" },
    });

    await wrapper.find("[data-test=delete-btn]").trigger("click");

    expect(wrapper.emitted("delete")).toHaveLength(1);
  });

  it("shows loading state", () => {
    const wrapper = mount(UserProfile, {
      props: { userId: 1, userName: "John", loading: true },
    });

    expect(wrapper.find("[data-test=loading]").exists()).toBe(true);
  });
});
```

### 9.2 Composable 测试

```typescript
import { describe, it, expect } from "vitest";
import { useCounter } from "@/composables/useCounter";

describe("useCounter", () => {
  it("initializes with default value", () => {
    const { count } = useCounter();
    expect(count.value).toBe(0);
  });

  it("increments correctly", () => {
    const { count, increment } = useCounter();
    increment();
    expect(count.value).toBe(1);
  });
});
```

---

## 10. 安全规范

```typescript
// ✅ 对用户输入进行转义（v-html 谨慎使用）
// ❌ 禁止直接使用 v-html 渲染用户输入
<div v-html="userInput" /> // XSS 风险！

// ✅ 使用 DOMPurify 净化 HTML
import DOMPurify from "dompurify";
const safeHtml = computed(() => DOMPurify.sanitize(rawHtml));

// ✅ API 请求携带 CSRF Token
const http = axios.create({
  headers: { "X-CSRF-Token": getCsrfToken() },
});

// ✅ 敏感信息不存储在前端
// 使用 httpOnly cookie 而非 localStorage 存储 token
```

---

## 11. 代码审查检查清单

提交代码前确保：

- [ ] 通过 ESLint 检查（`eslint .`）
- [ ] 通过 Prettier 格式化（`prettier --check .`）
- [ ] 通过 TypeScript 类型检查（`vue-tsc --noEmit`）
- [ ] 组件使用了 `<script setup>` 语法
- [ ] Props 使用 TypeScript 泛型定义
- [ ] 所有 emit 事件已声明
- [ ] 样式使用了 `scoped` 限制作用域
- [ ] 列表渲染使用了唯一 `key`（禁止 `index`）
- [ ] 复杂逻辑提取为 computed 或 composable
- [ ] 没有使用 `any` 类型
- [ ] 没有使用 `var` 声明
- [ ] API 调用有错误处理
- [ ] 没有硬编码的敏感信息
- [ ] 编写了组件测试
- [ ] 无内存泄漏（清理定时器、事件监听器）

---

## 12. 推荐工具

```bash
# 创建项目
npm create vue@latest

# 代码检查
npx eslint . --fix

# 格式化
npx prettier --write .

# 类型检查
npx vue-tsc --noEmit

# 测试
npx vitest

# 构建
npm run build

# 依赖管理
npx vue-upgrade --next  # Vue 版本升级
```

---

## 规范优先级

1. **必须遵守**: 组件结构规范、Props 类型定义、样式 scoped、ESLint 规则
2. **强烈建议**: Composables 复用、Pinia 状态管理、TypeScript 严格模式
3. **推荐使用**: Vue 3.4+ 新特性、性能优化手段、自动化测试
