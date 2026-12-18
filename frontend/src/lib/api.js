const KEY = 'checkit.session'

export function getSession() {
  try { return JSON.parse(localStorage.getItem(KEY)) } catch { return null }
}
export function setSession(s) {
  if (s) localStorage.setItem(KEY, JSON.stringify(s)); else localStorage.removeItem(KEY)
  window.dispatchEvent(new Event('checkit-auth'))
}

export async function api(path, { method = 'GET', body, form, raw } = {}) {
  const s = getSession()
  const headers = {}
  if (s?.token) headers.Authorization = `Bearer ${s.token}`
  let payload
  if (form) payload = form
  else if (body !== undefined) { headers['Content-Type'] = 'application/json'; payload = JSON.stringify(body) }
  const res = await fetch(path, { method, headers, body: payload })
  if (res.status === 401 && s) { setSession(null) }
  if (raw) return res
  const text = await res.text()
  const data = text ? (() => { try { return JSON.parse(text) } catch { return text } })() : null
  if (!res.ok) {
    const msg = (data && data.detail) ? (typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail)) : `HTTP ${res.status}`
    throw new Error(msg)
  }
  return data
}

export async function download(path, filename) {
  const res = await api(path, { raw: true })
  const blob = await res.blob()
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob); a.download = filename; a.click()
}

export function deviceKey() {
  let k = localStorage.getItem('checkit.device')
  if (!k) {
    const r = crypto.getRandomValues(new Uint8Array(12))
    k = 'web-' + Array.from(r, b => b.toString(16).padStart(2, '0')).join('')
    localStorage.setItem('checkit.device', k)
  }
  return k
}
