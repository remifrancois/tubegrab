import { createApp } from 'vue'
import { createRouter, createWebHistory } from 'vue-router'
import App from './App.vue'
import DownloadsView from './views/DownloadsView.vue'
import HistoryView from './views/HistoryView.vue'
import LibraryView from './views/LibraryView.vue'
import LogView from './views/LogView.vue'
import AboutView from './views/AboutView.vue'
import './style.css'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', component: DownloadsView, meta: { title: 'Downloads' } },
    { path: '/history', component: HistoryView, meta: { title: 'History' } },
    { path: '/library', component: LibraryView, meta: { title: 'Library' } },
    { path: '/log', component: LogView, meta: { title: 'Logs' } },
    { path: '/about', component: AboutView, meta: { title: 'About' } },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})
router.afterEach((to) => { document.title = `${to.meta.title} · Tubegrab` })

createApp(App).use(router).mount('#app')
