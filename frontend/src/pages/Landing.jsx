import { Link, Navigate } from 'react-router-dom'
import { ArrowRight, Building2, CheckCircle2, Eye, Fingerprint, GraduationCap, Layers, Lock, QrCode, Scale, ShieldCheck, Smartphone, Sparkles, Users } from 'lucide-react'
import { useAuth } from '../lib/auth'
import { setMode, useModeChoice } from '../lib/mode'
import { ThemeToggle } from '../lib/theme'
import { cx } from '../components/ui'

const COPY = {
  education: {
    eyebrow: 'For schools, colleges & universities',
    title: <>Catch proxy attendance<br className="hidden sm:block" /> <span className="text-brand-600">before it becomes a habit.</span></>,
    lead: 'CheckIt sits on top of the attendance you already take: QR, roll call, ID-card gates, biometrics or ERP exports. It quietly cross-checks them and shows your department exactly which marks don\u2019t add up, with the evidence.',
    who: [
      { icon: Users, t: 'Teachers', d: 'Project a rotating QR or take roll call. One tap, no extra work.' },
      { icon: Scale, t: 'Department admins', d: 'A short, ranked review queue with the evidence for every case.' },
      { icon: Eye, t: 'Dean / principal', d: 'Oversight of everything, including cases about staff.' },
      { icon: GraduationCap, t: 'Students', d: 'Check in from their own phone and see their own record.' },
    ],
    scenarios: ['A friend marks you present from their phone', 'Marked in class, but your ID card never entered campus', 'Present in two lectures at the same time', 'A teacher marks absent students present'],
    unit: 'class', units: 'classes', people: 'students', subject: 'Student',
  },
  organization: {
    eyebrow: 'For offices, factories & field teams',
    title: <>Stop buddy punching<br className="hidden sm:block" /> <span className="text-brand-600">without spying on anyone.</span></>,
    lead: 'CheckIt sits on top of the time-and-attendance you already run: badge gates, biometrics, shift QR or HRMS exports. It cross-checks them and shows HR exactly which punches don\u2019t add up, with the evidence.',
    who: [
      { icon: Users, t: 'Shift leads', d: 'Start a shift QR or mark the crew. No new hardware.' },
      { icon: Scale, t: 'HR managers', d: 'A short, ranked review queue with the evidence for every case.' },
      { icon: Eye, t: 'Operations head', d: 'Oversight of everything, including cases about managers.' },
      { icon: Building2, t: 'Employees', d: 'Punch in from their own phone and see their own record.' },
    ],
    scenarios: ['A colleague punches in for you', 'Punched in, but your badge never entered the site', 'On two shifts at the same time', 'A supervisor marks no-shows present'],
    unit: 'shift', units: 'shifts', people: 'employees', subject: 'Employee',
  },
}

const STEPS = [
  { icon: Layers, t: 'Connect what you have', d: 'QR, roll call, RFID gates, biometric, face, ERP/HRMS CSV. Any mix, no rip-and-replace.' },
  { icon: Sparkles, t: 'We cross-check every mark', d: '17 explainable rules plus pattern models compare each source against the others.' },
  { icon: Scale, t: 'A human decides', d: 'Suspicious marks become cases with a timeline of evidence. Nothing changes until someone confirms it.' },
]

export default function Landing() {
  const s = useAuth()
  const mode = useModeChoice()
  if (s?.token) return <Navigate to="/home" replace />
  const c = COPY[mode] || COPY.education

  return (
    <div className="min-h-full bg-white">
      {/* top bar */}
      <header className="sticky top-0 z-20 border-b border-zinc-100 bg-white/80 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-5">
          <Link to="/" className="flex items-center gap-2"><Logo /><span className="text-[17px] font-semibold tracking-tight">CheckIt</span></Link>
          <AudienceSwitch mode={mode} className="hidden sm:inline-flex" />
          <div className="flex items-center gap-2">
            <ThemeToggle />
            <Link to="/login" className="inline-flex h-9 items-center rounded-lg bg-zinc-900 px-4 text-sm font-medium text-white hover:bg-zinc-800">Sign in</Link>
          </div>
        </div>
      </header>

      {/* hero */}
      <section className="relative overflow-hidden">
        <div className="pointer-events-none absolute inset-x-0 -top-40 h-[480px] bg-[radial-gradient(ellipse_at_top,rgba(99,102,241,0.14),transparent_60%)]" />
        <div className="relative mx-auto grid max-w-6xl items-center gap-12 px-5 pt-14 pb-20 lg:grid-cols-[1.05fr_1fr] lg:pt-20">
          <div>
            <div className="mb-6 sm:hidden"><AudienceSwitch mode={mode} /></div>
            <div className="mb-4 inline-flex items-center gap-2 rounded-full border border-brand-100 bg-brand-50 px-3 py-1 text-xs font-medium text-brand-700">
              {mode === 'organization' ? <Building2 className="h-3.5 w-3.5" /> : <GraduationCap className="h-3.5 w-3.5" />}{c.eyebrow}
            </div>
            <h1 className="text-4xl leading-[1.1] font-semibold tracking-tight text-zinc-900 sm:text-5xl">{c.title}</h1>
            <p className="mt-5 max-w-xl text-[17px] leading-relaxed text-zinc-600">{c.lead}</p>
            <div className="mt-8 flex flex-wrap items-center gap-3">
              <Link to="/login" className="inline-flex h-11 items-center gap-2 rounded-lg bg-brand-600 px-5 text-[15px] font-medium text-white shadow-sm hover:bg-brand-700">Explore the live demo <ArrowRight className="h-4 w-4" /></Link>
              <a href="#how" className="inline-flex h-11 items-center rounded-lg px-4 text-[15px] font-medium text-zinc-700 hover:bg-zinc-100">How it works</a>
            </div>
            <p className="mt-6 flex items-center gap-2 text-sm text-zinc-500"><ShieldCheck className="h-4 w-4 text-emerald-600" />Flags, not verdicts. No mark is ever changed automatically.</p>
          </div>
          <HeroPreview c={c} />
        </div>
      </section>

      {/* what it catches */}
      <section className="border-y border-zinc-100 bg-zinc-50/60">
        <div className="mx-auto max-w-6xl px-5 py-14">
          <h2 className="text-center text-sm font-semibold uppercase tracking-wider text-zinc-500">What it catches</h2>
          <div className="mt-8 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {c.scenarios.map(x => (
              <div key={x} className="rounded-xl border border-zinc-200 bg-white p-4 text-[15px] text-zinc-800"><CheckCircle2 className="mb-2 h-5 w-5 text-brand-600" />{x}</div>
            ))}
          </div>
          <p className="mx-auto mt-6 max-w-2xl text-center text-sm text-zinc-500">…while staying quiet for the honest look-alikes: a broken gate, a new phone, approved leave, someone who arrived late.</p>
        </div>
      </section>

      {/* how */}
      <section id="how" className="mx-auto max-w-6xl scroll-mt-20 px-5 py-20">
        <h2 className="text-3xl font-semibold tracking-tight">How it works</h2>
        <p className="mt-2 max-w-xl text-zinc-600">Three steps. Your existing process stays exactly as it is.</p>
        <div className="mt-10 grid gap-6 md:grid-cols-3">
          {STEPS.map((x, i) => (
            <div key={x.t} className="relative rounded-2xl border border-zinc-200 p-6">
              <div className="mb-4 flex items-center gap-3">
                <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-50 text-brand-600"><x.icon className="h-5 w-5" /></div>
                <span className="text-sm font-medium text-zinc-400">Step {i + 1}</span>
              </div>
              <h3 className="text-lg font-semibold">{x.t}</h3>
              <p className="mt-1.5 text-[15px] leading-relaxed text-zinc-600">{x.d}</p>
            </div>
          ))}
        </div>
      </section>

      {/* who */}
      <section className="bg-zinc-950 text-white">
        <div className="mx-auto max-w-6xl px-5 py-20">
          <h2 className="text-3xl font-semibold tracking-tight">One platform, a clear job for everyone</h2>
          <div className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {c.who.map(x => (
              <div key={x.t} className="rounded-2xl bg-white/5 p-5 ring-1 ring-white/10">
                <x.icon className="h-5 w-5 text-brand-500" />
                <h3 className="mt-3 font-semibold">{x.t}</h3>
                <p className="mt-1 text-sm leading-relaxed text-zinc-400">{x.d}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* trust */}
      <section className="mx-auto grid max-w-6xl gap-6 px-5 py-20 md:grid-cols-3">
        {[
          { icon: Smartphone, t: 'Works on any phone', d: `Rotating, signed QR codes that expire in 20 seconds. One registered phone per ${c.subject.toLowerCase()}.` },
          { icon: Fingerprint, t: 'Privacy by default', d: 'No photos stored. Face matching only with recorded consent. Built for India\u2019s DPDP Act.' },
          { icon: Lock, t: 'Tamper-evident', d: 'Every review decision is written to a hash-chained audit log anyone can verify.' },
        ].map(x => (
          <div key={x.t}>
            <x.icon className="h-6 w-6 text-zinc-900" />
            <h3 className="mt-3 font-semibold">{x.t}</h3>
            <p className="mt-1 text-[15px] leading-relaxed text-zinc-600">{x.d}</p>
          </div>
        ))}
      </section>

      {/* cta */}
      <section className="mx-auto max-w-6xl px-5 pb-20">
        <div className="flex flex-col items-start justify-between gap-6 rounded-3xl bg-brand-600 p-8 text-white sm:flex-row sm:items-center sm:p-10">
          <div>
            <h2 className="text-2xl font-semibold tracking-tight">See it with a month of real-looking data</h2>
            <p className="mt-1 text-brand-100">Pick any role, with no sign-up. The demo comes with planted proxy cases to find.</p>
          </div>
          <Link to="/login" className="inline-flex h-11 shrink-0 items-center gap-2 rounded-lg bg-white px-5 text-[15px] font-medium text-brand-700 hover:bg-brand-50">Open the demo <ArrowRight className="h-4 w-4" /></Link>
        </div>
      </section>

      <footer className="border-t border-zinc-100">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-2 px-5 py-6 text-sm text-zinc-500">
          <span className="flex items-center gap-2"><Logo small />CheckIt</span>
          <span>AI-based attendance irregularity &amp; proxy detection</span>
        </div>
      </footer>
    </div>
  )
}

export function Logo({ small }) {
  return <img src="/logo.png" alt="" className={cx('shrink-0 rounded-lg object-contain', small ? 'h-7 w-7' : 'h-8 w-8')} />
}

export function AudienceSwitch({ mode, className }) {
  const opts = [{ v: 'education', l: 'Education', i: GraduationCap }, { v: 'organization', l: 'Organization', i: Building2 }]
  return (
    <div className={cx('inline-flex rounded-full bg-zinc-100 p-1', className)} role="tablist" aria-label="Who is this for">
      {opts.map(o => (
        <button key={o.v} role="tab" aria-selected={mode === o.v} onClick={() => setMode(o.v)}
          className={cx('inline-flex items-center gap-1.5 rounded-full px-4 py-1.5 text-sm font-medium transition', mode === o.v ? 'bg-white text-zinc-900 shadow-sm' : 'text-zinc-500 hover:text-zinc-800')}>
          <o.i className="h-4 w-4" />{o.l}
        </button>
      ))}
    </div>
  )
}

function HeroPreview({ c }) {
  return (
    <div className="relative">
      <div className="absolute -inset-4 rounded-[28px] bg-gradient-to-br from-brand-100 to-zinc-100" />
      <div className="relative rounded-2xl border border-zinc-200 bg-white p-5 shadow-xl shadow-brand-900/5">
        <div className="flex items-center justify-between">
          <div className="text-xs font-medium text-zinc-500">Review queue · today</div>
          <span className="rounded-full bg-rose-50 px-2 py-0.5 text-[11px] font-medium text-rose-700">3 need review</span>
        </div>
        <div className="mt-4 rounded-xl border border-zinc-200 p-4">
          <div className="flex items-center gap-2"><span className="h-2 w-2 rounded-full bg-rose-500" /><span className="text-sm font-semibold">One phone marked 2 {c.people}</span></div>
          <p className="mt-1.5 text-[13px] leading-relaxed text-zinc-600">The phone registered to <b>Aditya</b> also checked in <b>Aman</b> 4 seconds later, in the same {c.unit}.</p>
          <div className="relative mt-4 h-10">
            <div className="absolute inset-x-0 top-5 h-px bg-zinc-200" />
            <div className="absolute top-2 left-[10%] right-[10%] h-6 rounded bg-brand-50 ring-1 ring-brand-100" />
            <Dot l="44%" c="bg-emerald-500" t="Aditya 09:02:11" side="left" /><Dot l="47%" c="bg-rose-500" t="Aman 09:02:15" side="right" />
          </div>
          <div className="mt-3 flex gap-2">
            <span className="inline-flex h-8 items-center rounded-lg bg-zinc-900 px-3 text-xs font-medium text-white">Confirm</span>
            <span className="inline-flex h-8 items-center rounded-lg px-3 text-xs font-medium text-zinc-600 ring-1 ring-zinc-200">Dismiss with reason</span>
          </div>
        </div>
        <div className="mt-3 flex items-center gap-3 rounded-xl border border-zinc-100 bg-zinc-50 px-4 py-3">
          <span className="h-2 w-2 rounded-full bg-zinc-300" />
          <span className="text-[13px] text-zinc-500">Gate offline 08:40–09:10: <b className="font-medium text-zinc-700">212 marks auto-cleared</b></span>
        </div>
      </div>
    </div>
  )
}
const Dot = ({ l, c, t, side }) => (
  <div className="absolute top-3" style={{ left: l }}>
    <div className={cx('h-4 w-4 rounded-full ring-4 ring-white', c)} />
    <div className={cx('absolute top-5 whitespace-nowrap text-[10px] text-zinc-500', side === 'left' ? 'right-1' : side === 'right' ? 'left-1' : 'left-1/2 -translate-x-1/2')}>{t}</div>
  </div>
)
