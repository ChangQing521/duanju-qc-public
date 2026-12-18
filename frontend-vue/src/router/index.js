import { createRouter, createWebHistory } from 'vue-router'
import { isLoggedIn, getStoredUser } from '../api'

const routes = [
  { path: '/login', name: 'login', component: () => import('../views/LoginPage.vue'), meta: { public: true } },
  { path: '/', name: 'home', component: () => import('../views/HomePage.vue') },
  { path: '/video', name: 'video', component: () => import('../views/VideoPage.vue') },
  { path: '/subtitle', name: 'subtitle', component: () => import('../views/SubtitlePage.vue') },
  { path: '/script-split', name: 'script-split', component: () => import('../views/ScriptSplitPage.vue') },
  { path: '/video-to-srt', name: 'video-to-srt', component: () => import('../views/VideoToSrtPage.vue') },
  { path: '/check-subtitle', name: 'check-subtitle', component: () => import('../views/CheckSubtitlePage.vue') },
  { path: '/vocal-separation', name: 'vocal-separation', component: () => import('../views/VocalSeparationPage.vue') },
  { path: '/voice-clone', name: 'voice-clone', component: () => import('../views/VoiceClonePage.vue') },
  { path: '/admin', name: 'admin', component: () => import('../views/AdminPage.vue'), meta: { admin: true } },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach((to) => {
  if (!to.meta.public && !isLoggedIn()) {
    return { name: 'login' }
  }
  if (to.meta.admin) {
    const user = getStoredUser()
    if (!user || user.role !== 'admin') {
      return { name: 'home' }
    }
  }
  if (to.name === 'login' && isLoggedIn()) {
    return { name: 'home' }
  }
})

export default router
