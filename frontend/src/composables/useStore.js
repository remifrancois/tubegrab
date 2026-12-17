import { ref, readonly } from 'vue'

const jobs = ref([])
const files = ref([])
const info = ref(null)
const connected = ref(false)
const toasts = ref([])
let es = null
let started = false
let tid = 0

// ---- persisted preferences (localStorage) ----
const PREFS_KEY = 'tubegrab.prefs'
export function loadPrefs() {
  try { return JSON.parse(localStorage.getItem(PREFS_KEY)) || {} } catch { return {} }
}
export function savePrefs(patch) {
  try { localStorage.setItem(PREFS_KEY, JSON.stringify({ ...loadPrefs(), ...patch })) } catch { /* private mode */ }
}

// ---- desktop notifications ----
const canNotify = typeof window !== 'undefined' && 'Notification' in window
const notifyOn = ref(canNotify && loadPrefs().notify === true && Notification.permission === 'granted')

async function setNotify(on) {
  if (!canNotify) { toast('This browser does not support desktop notifications', 'error'); return }
  if (on && Notification.permission !== 'granted') {
    const p = await Notification.requestPermission()
    if (p !== 'granted') { toast('Notifications are blocked in the browser settings', 'error'); on = false }
  }
  notifyOn.value = on
  savePrefs({ notify: on })
  if (on) toast('Desktop notifications enabled', 'success')
}

function desktopNotify(title, body) {
  if (!notifyOn.value || Notification.permission !== 'granted') return
  if (!document.hidden && document.hasFocus()) return   // you are looking at the page: the toast is enough
  try { new Notification(title, { body, tag: 'tubegrab' }) } catch { /* ignore */ }
}

export function toast(message, type = 'info') {
  const id = ++tid
  toasts.value.push({ id, message, type })
  setTimeout(() => { toasts.value = toasts.value.filter((t) => t.id !== id) }, 4500)
}

async function api(path, opts = {}) {
  const res = await fetch(path, {
    ...opts,
    headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) },
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
  return data
}

export async function loadFiles() {
  try { files.value = (await api('/api/files')).files } catch { /* ignore */ }
}

export async function loadInfo() {
  try { info.value = await api('/api/info') } catch { /* keep the last known values */ }
}

function connect() {
  es = new EventSource('/api/events')
  es.onopen = () => { connected.value = true }
  es.onerror = () => { connected.value = false } // EventSource auto-reconnects
  es.addEventListener('jobs', (e) => {
    const next = JSON.parse(e.data).jobs
    const prev = new Map(jobs.value.map((j) => [j.id, j.status]))
    let refresh = false
    for (const j of next) {
      if (j.status === 'done' && prev.has(j.id) && prev.get(j.id) !== 'done') {
        toast(`Finished: ${j.title || j.url}`, 'success'); refresh = true
        desktopNotify('Download finished', j.title || j.url)
      } else if (j.status === 'error' && prev.has(j.id) && prev.get(j.id) !== 'error') {
        toast(`Failed: ${j.error || j.url}`, 'error')
        desktopNotify('Download failed', `${j.title || j.url}: ${j.error || 'error'}`)
      }
    }
    jobs.value = next
    if (refresh) loadFiles()
  })
}

export function useStore() {
  if (!started) { started = true; connect(); loadFiles(); loadInfo() }
  return {
    jobs: readonly(jobs), files: readonly(files), info: readonly(info), connected: readonly(connected),
    toasts: readonly(toasts), notifyOn: readonly(notifyOn), canNotify, setNotify,
    async preview(urls) {
      return (await api('/api/preview', { method: 'POST', body: JSON.stringify({ urls }) })).items
    },
    async createJobs(items, format, quality, hold = false, opts = {}) {
      const r = await api('/api/jobs', {
        method: 'POST',
        body: JSON.stringify({ items, format, quality, hold, embed: !!opts.embed, subs: opts.subs || '', max_minutes: opts.maxMinutes || 0,
          start_time: opts.startTime || '', end_time: opts.endTime || '' }),
      })
      const n = r.jobs.length
      toast(hold ? `${n} video${n > 1 ? 's' : ''} added to the queue (not started)`
                 : `${n} download${n > 1 ? 's' : ''} queued`, 'success')
    },
    start: (id) => api(`/api/jobs/${id}/start`, { method: 'POST' }),
    async startAll() {
      const r = await api('/api/jobs/start-all', { method: 'POST' })
      toast(`${r.started.length} download${r.started.length === 1 ? '' : 's'} started`, 'success')
    },
    pause: (id) => api(`/api/jobs/${id}/pause`, { method: 'POST' }),
    deleteJob: (id) => api(`/api/jobs/${id}`, { method: 'DELETE' }),
    stop: (id) => api(`/api/jobs/${id}/stop`, { method: 'POST' }),
    cancel: (id) => api(`/api/jobs/${id}/cancel`, { method: 'POST' }),
    retry: (id) => api(`/api/jobs/${id}/retry`, { method: 'POST' }),
    clearFinished: () => api('/api/jobs/clear', { method: 'POST' }),
    async deleteFile(name) {
      await api(`/api/files/${encodeURIComponent(name)}`, { method: 'DELETE' })
      await loadFiles()
      toast('File deleted', 'info')
    },
    async deleteFiles(names) {
      let ok = 0
      for (const n of names) {
        try { await api(`/api/files/${encodeURIComponent(n)}`, { method: 'DELETE' }); ok++ } catch { /* keep going */ }
      }
      await loadFiles()
      toast(`${ok} file${ok === 1 ? '' : 's'} deleted`, ok === names.length ? 'info' : 'error')
    },
    async renameFile(name, newName) {
      const r = await api('/api/files/rename', { method: 'POST', body: JSON.stringify({ name, new_name: newName }) })
      await loadFiles()
      toast('File renamed', 'success')
      return r.name
    },
    loadFiles,
    loadInfo,
    async openFolder() {
      await api('/api/open-folder', { method: 'POST', body: '{}' })
    },
  }
}
