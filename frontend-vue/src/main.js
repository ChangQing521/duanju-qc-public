import { createApp } from 'vue'
import { createPinia } from 'pinia'
import {
  ElAlert,
  ElButton,
  ElCard,
  ElCheckbox,
  ElDialog,
  ElDrawer,
  ElEmpty,
  ElForm,
  ElFormItem,
  ElIcon,
  ElInput,
  ElOption,
  ElProgress,
  ElRadioButton,
  ElRadioGroup,
  ElSelect,
  ElTable,
  ElTableColumn,
  ElTag,
  ElTooltip,
  ElUpload,
} from 'element-plus'
import 'element-plus/dist/index.css'
import 'element-plus/theme-chalk/dark/css-vars.css'
import {
  ArrowLeft,
  ChatDotRound,
  Collection,
  CopyDocument,
  Delete,
  Document,
  Download,
  Grid,
  Headset,
  Loading,
  MagicStick,
  Microphone,
  Operation,
  Setting,
  Upload,
  VideoPlay,
} from '@element-plus/icons-vue'
import App from './App.vue'
import router from './router'
import './styles/theme.css'

// Theme bootstrap — honor saved preference, default to dark
document.documentElement.classList.toggle('dark', localStorage.getItem('qc-theme') !== 'light')

const app = createApp(App)
app.use(createPinia())
app.use(router)

const elementComponents = {
  ElAlert,
  ElButton,
  ElCard,
  ElCheckbox,
  ElDialog,
  ElDrawer,
  ElEmpty,
  ElForm,
  ElFormItem,
  ElIcon,
  ElInput,
  ElOption,
  ElProgress,
  ElRadioButton,
  ElRadioGroup,
  ElSelect,
  ElTable,
  ElTableColumn,
  ElTag,
  ElTooltip,
  ElUpload,
}

for (const [key, component] of Object.entries(elementComponents)) {
  app.component(key, component)
}

const icons = {
  ArrowLeft,
  ChatDotRound,
  Collection,
  CopyDocument,
  Delete,
  Document,
  Download,
  Grid,
  Headset,
  Loading,
  MagicStick,
  Microphone,
  Operation,
  Setting,
  Upload,
  VideoPlay,
}

for (const [key, component] of Object.entries(icons)) {
  app.component(key, component)
}

app.mount('#app')
