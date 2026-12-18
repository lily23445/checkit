import { createContext, useContext, useEffect, useState } from 'react'
import { getSession } from './api'
import { useModeChoice } from './mode'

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
// Signed in: the mode is the institution's own (a college is always education, a company always organization).
// Signed out (landing, login): the audience the visitor picked.
export const useMode = () => {
  const tenantMode = useContext(Ctx)?.tenant?.mode
  const choice = useModeChoice()
  return tenantMode || choice
}
