export const TZ = 'Asia/Kolkata'

export const fmtTime = (iso) => iso ? new Date(iso).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', timeZone: TZ, hour12: false }) : '—'
export const fmtTimeS = (iso) => iso ? new Date(iso).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', second: '2-digit', timeZone: TZ, hour12: false }) : '—'
export const fmtDate = (iso) => iso ? new Date(iso.length === 10 ? iso + 'T12:00:00' : iso).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', timeZone: TZ }) : '—'
export const fmtDateTime = (iso) => iso ? `${fmtDate(iso)} ${fmtTime(iso)}` : '—'
export const pct = (v) => v == null ? '—' : `${v}%`

// Same engine, two vocabularies (tenant mode).
const LABELS = {
  education: { subject: 'Student', subjects: 'Students', capturer: 'Teacher', reviewer: 'Dept admin', oversight: 'Dean', session: 'Class', sessions: 'Classes', group: 'Division', org: 'institution', checkin: 'Class check-in', place: 'campus', lead: 'teachers' },
  organization: { subject: 'Employee', subjects: 'Employees', capturer: 'Shift lead', reviewer: 'HR manager', oversight: 'Operations head', session: 'Shift', sessions: 'Shifts', group: 'Team', org: 'company', checkin: 'Shift check-in', place: 'site', lead: 'shift leads' },
}
export const L = (mode, key) => (LABELS[mode] || LABELS.education)[key] || key

export const ROLE_NAMES = { admin: 'Admin', capturer: 'capturer', reviewer: 'reviewer', oversight: 'oversight', subject: 'subject' }

export const SOURCE_NAMES = { qr: 'QR', portal: 'Portal', manual: 'Roll call', csv: 'ERP/CSV', rfid: 'RFID', biometric: 'Biometric', face: 'Face', ocr: 'Register OCR' }

// Plain-language names for detection signals (codes stay internal).
export const RULES = {
  P1: 'Tried to mark twice', P2: 'One phone, several people', P3: 'Marked from outside the network', P4: 'Low identity confidence',
  P5: 'Marked outside session time', Q1: 'Forged or reused QR code', Q2: 'QR forwarded off-site', DB1: 'Unregistered phone',
  I1: 'Changed long after the fact', C1: 'No gate entry that day', C2: 'Impossible travel', C3: 'In two places at once',
  C4: 'Checked in far away', C5: 'On site but attended nothing', C6: 'Left during the session', T1: 'Marked far above evidence',
  O1: 'Missing exit punch', ML1: 'Sudden change in behaviour', ML2: 'Unusual session', B1: 'Possible buddy pattern',
}
export const ruleName = (r) => RULES[r] || r
export const DISMISS = [
  { value: 'legit_exception', label: 'Legitimate: leave, OD or permission' },
  { value: 'device_issue', label: 'Device or gate problem' },
  { value: 'false_positive_rule', label: 'The signal was wrong here' },
  { value: 'data_error', label: 'Data error' },
  { value: 'other', label: 'Other reason' },
]
