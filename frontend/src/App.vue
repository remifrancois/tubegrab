<script setup>
import { RouterLink, RouterView } from 'vue-router'
import { useStore } from './composables/useStore'
import { useTheme } from './composables/useTheme'
import Icon from './components/Icon.vue'
import ToastHost from './components/ToastHost.vue'

const { connected, jobs, notifyOn, setNotify, canNotify } = useStore()
const { dark, toggle: toggleTheme } = useTheme()
const active = (list) => list.filter((j) => ['queued', 'fetching', 'downloading', 'processing'].includes(j.status)).length
const link = 'relative flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium text-navy-100 transition hover:bg-white/10 hover:text-white'
</script>

<template>
  <div class="min-h-screen">
    <header class="sticky top-0 z-40 border-b border-white/10 bg-navy-900/95 backdrop-blur">
      <div class="mx-auto flex h-16 max-w-6xl items-center justify-between px-4 sm:px-6">
        <RouterLink to="/" class="flex items-center gap-3">
          <span class="grid size-9 place-items-center rounded-xl bg-gradient-to-br from-navy-400 to-navy-600 text-white shadow-lg shadow-navy-950/40">
            <Icon name="download" class="size-5" />
          </span>
          <span class="text-lg font-semibold tracking-tight text-white">Tube<span class="text-navy-300">grab</span></span>
        </RouterLink>

        <nav class="flex items-center gap-1" aria-label="Main">
          <RouterLink to="/" :class="link" active-class="" exact-active-class="!bg-white/15 !text-white" aria-label="Downloads">
            <Icon name="download" class="size-4" /><span class="hidden sm:inline">Downloads</span>
            <span v-if="active(jobs)" class="grid min-w-5 place-items-center rounded-full bg-navy-400 px-1.5 text-xs font-semibold text-white">{{ active(jobs) }}</span>
          </RouterLink>
          <RouterLink to="/history" :class="link" active-class="!bg-white/15 !text-white" aria-label="History">
            <Icon name="history" class="size-4" /><span class="hidden sm:inline">History</span>
          </RouterLink>
          <RouterLink to="/library" :class="link" active-class="!bg-white/15 !text-white" aria-label="Library">
            <Icon name="library" class="size-4" /><span class="hidden sm:inline">Library</span>
          </RouterLink>
          <RouterLink to="/log" :class="link" active-class="!bg-white/15 !text-white" aria-label="Logs">
            <Icon name="log" class="size-4" /><span class="hidden sm:inline">Logs</span>
          </RouterLink>
          <RouterLink to="/about" :class="link" active-class="!bg-white/15 !text-white" aria-label="About">
            <Icon name="info" class="size-4" /><span class="hidden sm:inline">About</span>
          </RouterLink>
          <button v-if="canNotify" type="button" :class="[link, notifyOn && '!bg-white/15 !text-white']" :aria-pressed="notifyOn"
                  :aria-label="notifyOn ? 'Turn off desktop notifications' : 'Turn on desktop notifications'"
                  :title="notifyOn ? 'Desktop notifications on' : 'Notify me when a download finishes'" @click="setNotify(!notifyOn)">
            <Icon name="bell" class="size-4" />
          </button>
          <button type="button" :class="link" :aria-pressed="dark" :aria-label="dark ? 'Switch to light mode' : 'Switch to dark mode'"
                  :title="dark ? 'Light mode' : 'Dark mode'" @click="toggleTheme">
            <Icon :name="dark ? 'sun' : 'moon'" class="size-4" />
          </button>
          <span class="ml-2 flex items-center gap-2 rounded-full bg-white/10 px-3 py-1.5 text-xs text-navy-100"
                :title="connected ? 'Live connection' : 'Reconnecting…'">
            <span :class="['size-2 rounded-full', connected ? 'animate-pulse-ring bg-emerald-400' : 'bg-amber-400']"></span>
            <span class="hidden sm:inline">{{ connected ? 'Live' : 'Reconnecting' }}</span>
          </span>
        </nav>
      </div>
    </header>

    <RouterView v-slot="{ Component }">
      <Transition name="fade" mode="out-in"><component :is="Component" /></Transition>
    </RouterView>
    <ToastHost />
  </div>
</template>
