import { ref, readonly } from 'vue'

const jobs = ref([])
const files = ref([])
const connected = ref(false)
const toasts = ref([])
let es = null
let started = false
let tid = 0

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
      } else if (j.status === 'error' && prev.has(j.id) && prev.get(j.id) !== 'error') {
        toast(`Failed: ${j.error || j.url}`, 'error')
      }
    }
    jobs.value = next
    if (refresh) loadFiles()
  })
}

export function useStore() {
  if (!started) { started = true; connect(); loadFiles() }
  return {
    jobs: readonly(jobs), files: readonly(files), connected: readonly(connected),
    toasts: readonly(toasts),
    async preview(urls) {
      return (await api('/api/preview', { method: 'POST', body: JSON.stringify({ urls }) })).items
    },
    async createJobs(items, format, quality, hold = false) {
      const r = await api('/api/jobs', { method: 'POST', body: JSON.stringify({ items, format, quality, hold }) })
      const n = r.jobs.length
      toast(hold ? `${n} video${n > 1 ? 's' : ''} added to the queue (not started)`
                 : `${n} download${n > 1 ? 's' : ''} queued`, 'success')
    },
    start: (id) => api(`/api/jobs/${id}/start`, { method: 'POST' }),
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
    loadFiles,
  }
}
