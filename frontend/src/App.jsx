import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import Layout from './components/Layout'
import { useAuth } from './lib/auth'
import Login, { homeFor } from './pages/Login'
import Landing from './pages/Landing'
import Dashboard from './pages/Dashboard'
import Flags from './pages/Flags'
import Sessions from './pages/Sessions'
import SessionDetail from './pages/SessionDetail'
import People from './pages/People'
import PersonDetail from './pages/PersonDetail'
import EvidenceRecord from './pages/EvidenceRecord'
import Capture from './pages/Capture'
import Projector from './pages/Projector'
import Checkin from './pages/Checkin'
import Setup from './pages/Setup'
import Reports from './pages/Reports'
import BuddyPairs from './pages/BuddyPairs'
import Analytics from './pages/Analytics'
import Exceptions from './pages/Exceptions'
import Me from './pages/Me'
import Audit from './pages/Audit'
import Timesheets from './pages/Timesheets'

function Home() {
  const s = useAuth()
  return <Navigate to={homeFor(s?.user?.role)} replace />
}

function RequireAuth({ children }) {
  const s = useAuth()
  const loc = useLocation()
  if (!s?.token) return <Navigate to={`/login?next=${encodeURIComponent(loc.pathname + loc.search)}`} replace />
  return children
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route path="/login" element={<Login />} />
      <Route path="/capture/qr/:sid" element={<RequireAuth><Projector /></RequireAuth>} />
      <Route element={<RequireAuth><Layout /></RequireAuth>}>
        <Route path="/home" element={<Home />} />
        <Route path="/dashboard" element={<Dashboard />} />
        <Route path="/flags" element={<Flags />} />
        <Route path="/sessions" element={<Sessions />} />
        <Route path="/sessions/:sid" element={<SessionDetail />} />
        <Route path="/people" element={<People />} />
        <Route path="/people/:pid" element={<PersonDetail />} />
        <Route path="/records/:kind/:id" element={<EvidenceRecord />} />
        <Route path="/capture" element={<Capture />} />
        <Route path="/checkin" element={<Checkin />} />
        <Route path="/setup" element={<Setup />} />
        <Route path="/reports" element={<Reports />} />
        <Route path="/buddy-pairs" element={<BuddyPairs />} />
        <Route path="/analytics" element={<Analytics />} />
        <Route path="/exceptions" element={<Exceptions />} />
        <Route path="/me" element={<Me />} />
        <Route path="/timesheets" element={<Timesheets />} />
        <Route path="/audit" element={<Audit />} />
        <Route path="*" element={<Home />} />
      </Route>
    </Routes>
  )
}
