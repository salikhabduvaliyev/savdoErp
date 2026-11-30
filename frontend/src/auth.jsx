import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import api, { branchStore, tokens } from './api'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(!!tokens.access)
  const [branch, setBranchState] = useState(branchStore.get())
  const [prefs, setPrefs] = useState({})
  const pending = useRef({})
  const timer = useRef(null)

  const loadMe = useCallback(async () => {
    try {
      const { data } = await api.get('/auth/me/')
      // tanlangan filial endi ruxsat etilmagan bo'lsa — tozalash
      const ids = (data.available_branches || []).map((b) => String(b.id))
      const cur = branchStore.get()
      if (cur && !ids.includes(cur)) { branchStore.set(''); setBranchState('') }
      if (!cur && ids.length === 1) { branchStore.set(ids[0]); setBranchState(ids[0]) }
      setUser(data)
      setPrefs(data.preferences || {})
    } catch {
      tokens.clear()
      setUser(null)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    if (tokens.access) loadMe()
  }, [loadMe])

  useEffect(() => {
    const onExpired = () => loadMe()
    window.addEventListener('erp:expired', onExpired)
    return () => window.removeEventListener('erp:expired', onExpired)
  }, [loadMe])

  const login = async (username, password) => {
    const { data } = await api.post('/auth/login/', { username, password })
    tokens.set(data)
    await loadMe()
  }

  const logout = () => {
    tokens.clear()
    branchStore.set('')
    setUser(null)
  }

  const setBranch = (id) => {
    branchStore.set(id)
    setBranchState(id ? String(id) : '')
  }

  /** Foydalanuvchi sozlamasi (serverda saqlanadi, 600 ms kechikish bilan) */
  const setPref = useCallback((key, value) => {
    setPrefs((p) => ({ ...p, [key]: value }))
    pending.current[key] = value
    clearTimeout(timer.current)
    timer.current = setTimeout(() => {
      const body = pending.current
      pending.current = {}
      api.patch('/auth/me/prefs/', body).catch(() => {})
    }, 600)
  }, [])

  return (
    <AuthContext.Provider value={{ user, loading, login, logout, reloadMe: loadMe, branch, setBranch, prefs, setPref }}>
      {children}
    </AuthContext.Provider>
  )
}

// eslint-disable-next-line react-refresh/only-export-components
export const useAuth = () => useContext(AuthContext)

const perm1 = (user, module) => user?.permissions?.[module] || {}
// bir nechta modul berilsa (massiv) — istalganida huquq bo'lsa yetarli
const perm = (user, module) => (Array.isArray(module)
  ? module.reduce((acc, m) => { const p = perm1(user, m); Object.keys(p).forEach((k) => { if (p[k] === true) acc[k] = true }); return acc }, {})
  : perm1(user, module))

/** Sahifa yoki qismni ko'rish huquqi (kalitlar — backend accounts/access.py); massiv — istalgani */
// eslint-disable-next-line react-refresh/only-export-components
export const can = (user, module) => !!perm(user, module).view
// eslint-disable-next-line react-refresh/only-export-components
export const canCreate = (user, module) => !!perm(user, module).create
/** Tahrirlash huquqi */
// eslint-disable-next-line react-refresh/only-export-components
export const canEdit = (user, module) => !!perm(user, module).edit
// eslint-disable-next-line react-refresh/only-export-components
export const canDelete = (user, module) => !!perm(user, module).delete
/** Aniq amal: canDo(user, 'products', 'export') */
// eslint-disable-next-line react-refresh/only-export-components
export const canDo = (user, module, act) => !!perm(user, module)[act]
/** Ko'rish doirasi: own | department | branch | all */
// eslint-disable-next-line react-refresh/only-export-components
export const scopeOf = (user, module) => perm1(user, module).scope || 'all'
/** Bitta sahifadagi amallar: { create, edit, remove } */
// eslint-disable-next-line react-refresh/only-export-components
export const rightsOf = (user, module) => ({ create: canCreate(user, module), edit: canEdit(user, module), remove: canDelete(user, module) })
/** Hujjatni o'tkazish (MoySklad "Проводить") */
// eslint-disable-next-line react-refresh/only-export-components
export const canPost = (user, module) => !!perm(user, module).post
