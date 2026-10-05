// Applies the saved (or system) color scheme before the app renders, to avoid a light flash.
// Kept as an external file because the Content-Security-Policy blocks inline scripts.
(function () {
  try {
    var p = JSON.parse(localStorage.getItem('tubegrab.prefs') || '{}')
    var dark = typeof p.dark === 'boolean' ? p.dark : window.matchMedia('(prefers-color-scheme: dark)').matches
    if (dark) document.documentElement.classList.add('dark')
  } catch (e) { /* ignore */ }
})()
