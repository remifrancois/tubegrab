import { ref } from 'vue'
import { loadPrefs, savePrefs } from './useStore'

const stored = loadPrefs().dark
const dark = ref(typeof stored === 'boolean' ? stored : window.matchMedia('(prefers-color-scheme: dark)').matches)

function apply() {
  document.documentElement.classList.toggle('dark', dark.value)
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', dark.value ? '#0a1120' : '#0b1e3f')
}
apply()

export function useTheme() {
  return {
    dark,
    toggle() { dark.value = !dark.value; savePrefs({ dark: dark.value }); apply() },
  }
}
