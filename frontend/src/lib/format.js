export const TZ = 'Asia/Kolkata'

export const fmtTime = (iso) => iso ? new Date(iso).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', timeZone: TZ, hour12: false }) : '—'
export const fmtTimeS = (iso) => iso ? new Date(iso).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', second: '2-digit', timeZone: TZ, hour12: false }) : '—'
export const fmtDate = (iso) => iso ? new Date(iso.length === 10 ? iso + 'T12:00:00' : iso).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', timeZone: TZ }) : '—'
export const fmtDateTime = (iso) => iso ? `${fmtDate(iso)} ${fmtTime(iso)}` : '—'
export const pct = (v) => v == null ? '—' : `${v}%`

// Same engine, two vocabularies (tenant mode).
const LABELS = {
  education: { subject: 'Student', subjects: 'Students', capturer: 'Teacher', reviewer: 'Dept admin', oversight: 'Dean', session: 'Class', sessions: 'Classes', group: 'Division' },
  organization: { subject: 'Employee', subjects: 'Employees', capturer: 'Shift lead', reviewer: 'HR manager', oversight: 'Operations head', session: 'Shift', sessions: 'Shifts', group: 'Team' },
}
export const L = (mode, key) => (LABELS[mode] || LABELS.education)[key] || key

export const ROLE_NAMES = { admin: 'Admin', capturer: 'capturer', reviewer: 'reviewer', oversight: 'oversight', subject: 'subject' }

export const SOURCE_NAMES = { qr: 'QR', portal: 'Portal', manual: 'Roll call', csv: 'ERP/CSV', rfid: 'RFID', biometric: 'Biometric', face: 'Face', ocr: 'Register OCR' }
