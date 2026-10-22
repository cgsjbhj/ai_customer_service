import { createApp } from 'vue'

import '@/styles/main.css'
import '@/styles/motion.css'

import App from './App.vue'
import router from './router'
import { setupNaiveUi } from './plugins/naive-ui'

const app = createApp(App)
setupNaiveUi(app)
app.use(router)
app.mount('#app')
