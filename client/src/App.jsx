import { BrowserRouter, Link, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { Bot, FileText, History, LogIn, LogOut, Mic, User } from 'lucide-react'
import { AuthGateCard } from './components/AuthGateCard'
import { FinalReportView } from './components/FinalReportView'
import { InterviewSetupForm } from './components/InterviewSetupForm'
import { InterviewStudio } from './components/InterviewStudio'
import { RealInterviewLobby } from './components/RealInterviewLobby'
import { RealInterviewStudio } from './components/RealInterviewStudio'
import { useAuth } from './context/AuthContext'
import { AuthProvider } from './context/AuthProvider'
import { useVoiceInterview } from './hooks/useVoiceInterview'
import { HistoryPage } from './pages/HistoryPage'
import { ResumeAnalyzerPage } from './pages/ResumeAnalyzerPage'

function VoiceInterviewPage() {
  const { user } = useAuth()
  const location = useLocation()
  const interview = useVoiceInterview(user)

  const handleStartConfigured = (config) => {
    if (config.mode === 'real') {
      interview.enterRealLobby(config)
    } else {
      interview.startInterview(config)
    }
  }

  if (interview.finalReport) {
    return (
      <FinalReportView
        report={interview.finalReport}
        onRestart={interview.resetInterview}
        saveStatus={interview.saveStatus}
      />
    )
  }

  if (interview.lobbyConfig) {
    return (
      <RealInterviewLobby
        config={interview.lobbyConfig}
        onJoin={interview.joinFromLobby}
        onCancel={interview.cancelRealLobby}
      />
    )
  }

  if (interview.sessionConfig) {
    return interview.sessionConfig.mode === 'real' ? (
      <RealInterviewStudio interview={interview} />
    ) : (
      <InterviewStudio interview={interview} />
    )
  }

  return (
    <InterviewSetupForm
      onStart={handleStartConfigured}
      initialResume={location.state || null}
    />
  )
}

function AuthPage() {
  const navigate = useNavigate()
  return (
    <AuthGateCard
      onSuccess={() => navigate('/resume')}
    />
  )
}

function Navbar() {
  const { pathname } = useLocation()
  const { user, logout } = useAuth()

  const linkClass = (path) =>
    `inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-sm font-medium transition ${
      pathname === path
        ? 'bg-sky-500/15 text-sky-300 border border-sky-500/30'
        : 'text-slate-400 hover:bg-slate-800/70 hover:text-slate-200'
    }`

  return (
    <header className="border-b border-slate-800 bg-slate-950/90 backdrop-blur">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-4 py-3.5">
        <Link to="/" className="flex items-center gap-2.5 font-bold text-white">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-sky-500 text-slate-950">
            <Bot className="h-5 w-5" />
          </span>
          <span>AI Interview &amp; Resume Studio</span>
        </Link>

        <nav className="flex flex-wrap items-center gap-2">
          <Link to="/" className={linkClass('/')}>
            <Mic className="h-4 w-4" />
            Voice Interview
          </Link>
          <Link to="/resume" className={linkClass('/resume')}>
            <FileText className="h-4 w-4" />
            Resume ATS
          </Link>
          <Link to="/history" className={linkClass('/history')}>
            <History className="h-4 w-4" />
            History
          </Link>

          {user ? (
            <div className="ml-2 flex items-center gap-2 border-l border-slate-800 pl-3">
              <span className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-300">
                <User className="h-3.5 w-3.5 text-sky-400" />
                {user.name}
              </span>
              <button
                type="button"
                onClick={logout}
                className="inline-flex items-center gap-1 rounded-xl border border-slate-800 px-2.5 py-1.5 text-xs text-slate-400 hover:bg-slate-800 hover:text-white"
              >
                <LogOut className="h-3.5 w-3.5" />
                Sign Out
              </button>
            </div>
          ) : (
            <Link
              to="/auth"
              className="ml-2 inline-flex items-center gap-1.5 rounded-xl border border-sky-500/30 bg-sky-500/10 px-3.5 py-2 text-xs font-semibold text-sky-300 hover:bg-sky-500/20"
            >
              <LogIn className="h-3.5 w-3.5" />
              Sign In
            </Link>
          )}
        </nav>
      </div>
    </header>
  )
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <div className="min-h-screen bg-slate-950 text-slate-100">
          <Navbar />
          <main className="px-4 py-8">
            <Routes>
              <Route path="/" element={<VoiceInterviewPage />} />
              <Route path="/resume" element={<ResumeAnalyzerPage />} />
              <Route path="/history" element={<HistoryPage />} />
              <Route path="/auth" element={<AuthPage />} />
            </Routes>
          </main>
        </div>
      </BrowserRouter>
    </AuthProvider>
  )
}
