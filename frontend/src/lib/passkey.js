// Passkeys (WebAuthn): the phone's own fingerprint / face lock confirms each check-in.
// Only works on https:// pages (or localhost) in browsers with a platform authenticator.
import { api, deviceKey } from './api'

const toBuf = s => Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((s.length + 3) % 4)), c => c.charCodeAt(0)).buffer
const toB64 = b => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')

export const passkeySupported = () => !!(window.isSecureContext && window.PublicKeyCredential && navigator.credentials)

export async function hasBiometric() {
  if (!passkeySupported()) return false
  try { return await PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable() } catch { return false }
}

function friendly(e) {
  if (e?.name === 'NotAllowedError') return 'The fingerprint/face prompt was cancelled or timed out.'
  if (e?.name === 'InvalidStateError') return 'This phone already has a fingerprint/face lock for CheckIt. Ask your teacher to reset it if it isn\'t working.'
  if (e?.name === 'SecurityError') return 'Open CheckIt from its https:// link to use your fingerprint or face.'
  return e?.message || String(e)
}

export async function registerPasskey() {
  const { options: o, token } = await api('/api/passkey/register/options', { method: 'POST' })
  const publicKey = { ...o, challenge: toBuf(o.challenge), user: { ...o.user, id: toBuf(o.user.id) },
    excludeCredentials: (o.excludeCredentials || []).map(c => ({ ...c, id: toBuf(c.id) })) }
  let c
  try { c = await navigator.credentials.create({ publicKey }) } catch (e) { throw new Error(friendly(e)) }
  const credential = { id: c.id, rawId: toB64(c.rawId), type: c.type, authenticatorAttachment: c.authenticatorAttachment,
    clientExtensionResults: c.getClientExtensionResults?.() || {},
    response: { clientDataJSON: toB64(c.response.clientDataJSON), attestationObject: toB64(c.response.attestationObject),
      transports: c.response.getTransports?.() || [] } }
  return api('/api/passkey/register/verify', { method: 'POST', body: { credential, token, device_fp: deviceKey() } })
}

// Returns {credential, token} to attach to a check-in, or {error} if the student cancelled.
export async function confirmWithPasskey() {
  const { options: o, token } = await api('/api/passkey/auth/options', { method: 'POST' })
  const publicKey = { ...o, challenge: toBuf(o.challenge), allowCredentials: (o.allowCredentials || []).map(c => ({ ...c, id: toBuf(c.id) })) }
  let a
  try { a = await navigator.credentials.get({ publicKey }) } catch (e) { return { error: friendly(e) } }
  return { token, credential: { id: a.id, rawId: toB64(a.rawId), type: a.type, clientExtensionResults: a.getClientExtensionResults?.() || {},
    response: { clientDataJSON: toB64(a.response.clientDataJSON), authenticatorData: toB64(a.response.authenticatorData),
      signature: toB64(a.response.signature), userHandle: a.response.userHandle ? toB64(a.response.userHandle) : null } } }
}
