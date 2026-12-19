import { createElement, useEffect, useState } from 'react'
import { Moon, Sun } from 'lucide-react'

const KEY = 'checkit.theme'
const EVT = 'checkit-theme-change'

export function getTheme() {
  try {
    const t = localStorage.getItem(KEY)
    if (t === 'light' || t === 'dark') return t
  } catch {}
  const d = typeof document !== 'undefined' ? document.documentElement.dataset.theme : null
  return d === 'light' ? 'light' : 'dark'
}

export function applyTheme(theme) {
  const next = theme === 'light' ? 'light' : 'dark'
  if (typeof document !== 'undefined') document.documentElement.dataset.theme = next
  try { localStorage.setItem(KEY, next) } catch {}
  if (typeof window !== 'undefined') window.dispatchEvent(new CustomEvent(EVT, { detail: next }))
}

export function useTheme() {
  const [theme, setTheme] = useState(getTheme)
  useEffect(() => {
    const sync = e => setTheme(e?.detail === 'light' ? 'light' : getTheme())
    window.addEventListener(EVT, sync)
    return () => window.removeEventListener(EVT, sync)
  }, [])
  const toggle = () => applyTheme(theme === 'dark' ? 'light' : 'dark')
  return [theme, toggle]
}

export function ThemeToggle({ className = '' }) {
  const [theme, toggle] = useTheme()
  const isDark = theme === 'dark'
  const label = isDark ? 'Switch to light mode' : 'Switch to dark mode'
  return createElement(
    'button',
    {
      type: 'button',
      onClick: toggle,
      title: label,
      'aria-label': label,
      className: `inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-zinc-500 transition hover:bg-zinc-200/60 hover:text-zinc-900 ${className}`,
    },
    createElement(isDark ? Sun : Moon, { className: 'h-4 w-4' })
  )
}
