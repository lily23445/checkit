import { createContext, useContext, useEffect, useState } from 'react'
import { getSession } from './api'

const Ctx = createContext(null)

export function AuthProvider({ children }) {
  const [s, setS] = useState(getSession())
  useEffect(() => {
    const h = () => setS(getSession())
    window.addEventListener('checkit-auth', h)
    return () => window.removeEventListener('checkit-auth', h)
  }, [])
  return <Ctx.Provider value={s}>{children}</Ctx.Provider>
}

export const useAuth = () => useContext(Ctx)
export const useMode = () => useContext(Ctx)?.tenant?.mode || 'education'
