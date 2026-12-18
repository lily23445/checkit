import { useEffect, useState } from 'react'
// Audience the visitor picked on the landing page: changes vocabulary everywhere (same engine).
const KEY = 'checkit.mode'
export const getMode = () => localStorage.getItem(KEY)
export const setMode = (m) => { localStorage.setItem(KEY, m); window.dispatchEvent(new Event('checkit-mode')) }
export function useModeChoice(fallback = 'education') {
  const [m, setM] = useState(getMode() || fallback)
  useEffect(() => { const h = () => setM(getMode() || fallback); window.addEventListener('checkit-mode', h); return () => window.removeEventListener('checkit-mode', h) }, [fallback])
  return m
}
