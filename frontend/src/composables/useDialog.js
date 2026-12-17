import { nextTick, onBeforeUnmount, onMounted } from 'vue'

const FOCUSABLE = [
  'a[href]', 'button:not([disabled])', 'input:not([disabled])',
  'select:not([disabled])', 'textarea:not([disabled])',
  'audio[controls]', 'video[controls]',
  '[tabindex]:not([tabindex="-1"])',
].join(',')

/**
 * Modal keyboard behaviour: focus the initial control, trap Tab inside the
 * dialog, close on Escape, and restore focus to the trigger on close.
 */
export function useDialog(dialog, close, initialFocus) {
  let restoreTo = null

  function onKeydown(e) {
    if (e.key === 'Escape') {
      e.preventDefault()
      close()
      return
    }
    if (e.key !== 'Tab' || !dialog.value) return
    const items = [...dialog.value.querySelectorAll(FOCUSABLE)].filter((el) => el.getClientRects().length)
    if (!items.length) {
      e.preventDefault()
      dialog.value.focus()
      return
    }
    const first = items[0]
    const last = items[items.length - 1]
    const active = document.activeElement
    if (e.shiftKey && (active === first || !dialog.value.contains(active))) {
      e.preventDefault()
      last.focus()
    } else if (!e.shiftKey && (active === last || !dialog.value.contains(active))) {
      e.preventDefault()
      first.focus()
    }
  }

  onMounted(() => {
    restoreTo = document.activeElement
    window.addEventListener('keydown', onKeydown)
    nextTick(() => (initialFocus?.value || dialog.value)?.focus())
  })

  onBeforeUnmount(() => {
    window.removeEventListener('keydown', onKeydown)
    if (restoreTo?.isConnected && typeof restoreTo.focus === 'function') restoreTo.focus()
  })
}