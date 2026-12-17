export function formatBytes(n) {
  if (!n && n !== 0) return ''
  const u = ['B', 'KB', 'MB', 'GB', 'TB']
  let i = 0
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++ }
  return `${n.toFixed(i ? 1 : 0)} ${u[i]}`
}

export function timeAgo(ts) {
  const s = Math.max(0, Math.floor(Date.now() / 1000 - ts))
  if (s < 60) return 'just now'
  if (s < 3600) return `${Math.floor(s / 60)} min ago`
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`
  return `${Math.floor(s / 86400)} d ago`
}

export const AUDIO_EXTS = ['mp3', 'm4a', 'opus', 'ogg', 'wav', 'flac', 'aac']

export function isAudioFile(name) {
  const ext = (name || '').split('.').pop().toLowerCase()
  return AUDIO_EXTS.includes(ext)
}

export const FORMATS = [
  { value: 'mp4', label: 'MP4', sub: 'Video + audio', kind: 'video' },
  { value: 'mkv', label: 'MKV', sub: 'Best codecs', kind: 'video' },
  { value: 'mp3', label: 'MP3', sub: 'Audio only', kind: 'audio' },
  { value: 'm4a', label: 'M4A', sub: 'Audio only', kind: 'audio' },
]
export const VIDEO_QUALITIES = [
  { value: 'best', label: 'Best' }, { value: '2160', label: '4K · 2160p' },
  { value: '1440', label: '1440p' }, { value: '1080', label: '1080p' },
  { value: '720', label: '720p' }, { value: '480', label: '480p' }, { value: '360', label: '360p' },
]
export const AUDIO_QUALITIES = [
  { value: 'best', label: 'Best' }, { value: '320', label: '320 kbps' },
  { value: '192', label: '192 kbps' }, { value: '128', label: '128 kbps' },
]

export const LIVE_INFO = {
  is_live: { label: 'LIVE now', cls: 'bg-red-100 text-red-700', hint: 'Will be recorded from now until you press “Stop & save” or the stream ends.' },
  is_upcoming: { label: 'Scheduled', cls: 'bg-amber-100 text-amber-800', hint: 'Not started yet — the app will wait and start recording when it goes live.' },
  was_live: { label: 'Live replay', cls: 'bg-violet-100 text-violet-800', hint: 'Recorded live stream — downloaded like a normal video.' },
  post_live: { label: 'Live ended', cls: 'bg-violet-100 text-violet-800', hint: 'Live just ended; the replay may still be processing by YouTube.' },
}

export function formatDuration(sec) {
  if (!sec) return ''
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = Math.floor(sec % 60)
  const mm = String(m).padStart(h ? 2 : 1, '0'), ss = String(s).padStart(2, '0')
  return h ? `${h}:${mm}:${ss}` : `${mm}:${ss}`
}

const YT_HOST = /^(www\.|m\.|music\.)?(youtube\.com|youtu\.be)$/
const VIDEO_ID = /^[\w-]{11}$/

/**
 * Reduce any YouTube link to its canonical video URL:
 *   https://www.youtube.com/watch?v=VWsmc6IHSRI&t=84s&pp=…  ->  https://www.youtube.com/watch?v=VWsmc6IHSRI
 * Handles watch, youtu.be, /shorts, /live and /embed links. Anything else is returned unchanged.
 */
export function cleanUrl(raw) {
  const text = (raw || '').trim()
  let u
  try { u = new URL(/^https?:\/\//i.test(text) ? text : `https://${text}`) } catch { return text }
  if (!YT_HOST.test(u.hostname)) return text
  let id = ''
  if (u.hostname === 'youtu.be') {
    id = u.pathname.split('/')[1] || ''
  } else if (u.pathname === '/watch') {
    id = u.searchParams.get('v') || ''
  } else {
    const m = u.pathname.match(/^\/(?:shorts|live|embed)\/([\w-]{11})/)
    id = m ? m[1] : ''
  }
  return VIDEO_ID.test(id) ? `https://www.youtube.com/watch?v=${id}` : text
}
