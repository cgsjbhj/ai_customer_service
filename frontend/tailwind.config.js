/** @type {import('tailwindcss').Config} */
// Tailwind v4 默认采用 CSS-first 配置（自定义 token 见 src/styles/main.css 的 @theme）。
// 此文件非 v4 必需，仅用于内容扫描显式声明与未来扩展、IDE 智能提示。
export default {
  content: ['./index.html', './src/**/*.{vue,js,ts,jsx,tsx}'],
  theme: {
    extend: {},
  },
  plugins: [],
}
