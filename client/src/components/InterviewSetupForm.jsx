import { useCallback, useEffect, useState } from 'react'
import { Activity, FileText, Mic, Play, RefreshCw, ShieldCheck, Sparkles, Video } from 'lucide-react'
import { aiHttpClient, apiClient } from '../config/api'
import { useAuth } from '../context/AuthContext'

const PRESET_ROLES = [
  'Python Backend Developer',
  'Full Stack Developer (MERN)',
  'AI / ML Engineer',
  'Software Development Engineer',
  'Data Structures & Algorithms',
]

export function InterviewSetupForm({ onStart, initialResume = null }) {
  const { user } = useAuth()
  const [jobRole, setJobRole] = useState(
    initialResume?.jobRole || 'Python Backend Developer',
  )
  const [mode, setMode] = useState('practice')
  const [difficulty, setDifficulty] = useState('medium')
  const [maxQuestions, setMaxQuestions] = useState(3)
  const [enableWebcam, setEnableWebcam] = useState(true)
  const [resumeId, setResumeId] = useState(initialResume?.resumeId || '')
  const [resumeSummary, setResumeSummary] = useState(
    initialResume?.resumeSummary ||
      'Python, FastAPI, MongoDB, React, REST APIs, Data Structures',
  )
  const [savedResumes, setSavedResumes] = useState([])
  const [health, setHealth] = useState({ loading: true, data: null, error: false })

  const checkHealth = useCallback(async () => {
    setHealth((prev) => ({ ...prev, loading: true }))
    try {
      const res = await aiHttpClient.get('/health')
      setHealth({ loading: false, data: res.data, error: false })
    } catch {
      setHealth({ loading: false, data: null, error: true })
    }
  }, [])

  useEffect(() => {
    let active = true
    const runCheck = async () => {
      try {
        const res = await aiHttpClient.get('/health')
        if (active) setHealth({ loading: false, data: res.data, error: false })
      } catch {
        if (active) setHealth({ loading: false, data: null, error: true })
      }
    }
    runCheck()

    const timer = setInterval(() => {
      if (active) runCheck()
    }, 4000)

    return () => {
      active = false
      clearInterval(timer)
    }
  }, [])

  useEffect(() => {
    if (!user) return
    let active = true
    apiClient
      .get('/api/resumes')
      .then((res) => {
        if (active) setSavedResumes(res.data.resumes || [])
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [user])

  const isServiceOffline = health.error
  const isOllamaOffline = Boolean(health.data && health.data.ollama_status !== 'online')
  const isStartBlocked = isServiceOffline || isOllamaOffline

  const handleResumeSelect = (selectedId) => {
    setResumeId(selectedId)
    const found = savedResumes.find((r) => r._id === selectedId)
    if (found) {
      setJobRole(found.jobRole || jobRole)
      if (found.interviewResumeSummary) {
        setResumeSummary(found.interviewResumeSummary)
      }
    }
  }

  const handleSubmit = (e) => {
    e.preventDefault()
    if (isStartBlocked) return
    onStart({
      jobRole: jobRole.trim() || 'Software Engineer',
      mode,
      difficulty,
      maxQuestions,
      enableWebcam,
      resumeId: resumeId || null,
      resumeSummary: resumeSummary.trim(),
    })
  }

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      {/* Live AI Service Status Banner */}
      <div
        className={`flex flex-wrap items-center justify-between gap-3 rounded-2xl border px-5 py-3.5 ${
          isServiceOffline
            ? 'border-rose-500/40 bg-rose-950/30'
            : isOllamaOffline
              ? 'border-amber-500/40 bg-amber-950/30'
              : 'border-slate-800 bg-slate-900/70'
        }`}
      >
        <div className="flex items-center gap-3">
          <Activity
            className={`h-5 w-5 shrink-0 ${
              isServiceOffline
                ? 'text-rose-400'
                : health.loading && !health.data
                  ? 'text-amber-400'
                  : 'text-emerald-400'
            }`}
          />
          <div className="text-sm">
            {health.loading && !health.data && !isServiceOffline && (
              <span className="text-slate-300">Checking local AI service on port 8000...</span>
            )}
            {isServiceOffline && (
              <span className="text-rose-200">
                <strong>AI Service Offline (Port 8000):</strong> Start FastAPI Uvicorn in{' '}
                <code className="rounded bg-slate-900 px-1.5 py-0.5 text-xs">ai-service/</code> to
                enable the interview button.
              </span>
            )}
            {health.data && isOllamaOffline && (
              <span className="text-amber-200">
                <strong>Ollama LLM Offline:</strong> Open the Ollama app or run{' '}
                <code className="rounded bg-slate-900 px-1.5 py-0.5 text-xs">ollama serve</code> in
                a terminal (model: <strong>{health.data.ollama_model}</strong>).
              </span>
            )}
            {health.data && !isOllamaOffline && (
              <span className="text-slate-200">
                AI Engine Online — LLM:{' '}
                <strong className="text-emerald-400">{health.data.ollama_model}</strong> (
                {health.data.ollama_status}) | STT:{' '}
                <strong className="text-sky-400">{health.data.whisper_model}</strong> | TTS:{' '}
                <strong className="text-violet-400">Piper</strong>
              </span>
            )}
          </div>
        </div>

        <button
          type="button"
          onClick={checkHealth}
          className="inline-flex items-center gap-1.5 rounded-full border border-slate-700 bg-slate-800 px-3 py-1 text-xs font-medium text-slate-200 hover:bg-slate-700"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${health.loading ? 'animate-spin' : ''}`} />
          {isServiceOffline ? 'Retry Connection' : 'Refresh Status'}
        </button>
      </div>

      <form
        onSubmit={handleSubmit}
        className="space-y-6 rounded-2xl border border-slate-800 bg-slate-900/80 p-6 shadow-xl sm:p-8"
      >
        <div>
          <h1 className="text-2xl font-bold text-white sm:text-3xl">
            Real-Time Voice Mock Interview Studio
          </h1>
          <p className="mt-1.5 text-sm text-slate-400">
            Speak one-to-one with your local AI interviewer using Whisper STT, Ollama LLM, and
            Piper TTS.
          </p>
        </div>

        {initialResume?.fileName && (
          <div className="flex items-center gap-2 rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-200">
            <FileText className="h-4 w-4 shrink-0 text-emerald-400" />
            Tailored with analyzed resume: <strong>{initialResume.fileName}</strong>
          </div>
        )}

        {/* Mode Selection Cards */}
        <div className="grid gap-4 sm:grid-cols-2">
          <button
            type="button"
            onClick={() => setMode('practice')}
            className={`rounded-xl border p-4 text-left transition ${
              mode === 'practice'
                ? 'border-emerald-500 bg-emerald-500/10 ring-1 ring-emerald-500/40'
                : 'border-slate-800 bg-slate-950/60 hover:border-slate-700'
            }`}
          >
            <div className="flex items-center gap-2 font-semibold text-white">
              <Sparkles className="h-4 w-4 text-emerald-400" />
              Practice Mode (Coach)
            </div>
            <p className="mt-1 text-xs leading-relaxed text-slate-400">
              AI politely explains mistakes and missing concepts immediately after every answer, then
              asks a follow-up.
            </p>
          </button>

          <button
            type="button"
            onClick={() => setMode('real')}
            className={`rounded-xl border p-4 text-left transition ${
              mode === 'real'
                ? 'border-sky-500 bg-sky-500/10 ring-1 ring-sky-500/40'
                : 'border-slate-800 bg-slate-950/60 hover:border-slate-700'
            }`}
          >
            <div className="flex items-center gap-2 font-semibold text-white">
              <ShieldCheck className="h-4 w-4 text-sky-400" />
              Real Interview Mode
            </div>
            <p className="mt-1 text-xs leading-relaxed text-slate-400">
              Includes pre-interview posture &amp; lighting check, hands-free 1-on-1 call across
              resume, tech &amp; HR rounds, plus final Hiring Verdict &amp; Talking-Style report.
            </p>
          </button>
        </div>

        {/* Saved Resume Selector (for signed-in users) */}
        {savedResumes.length > 0 && (
          <div>
            <label className="mb-1.5 block text-sm font-medium text-slate-300">
              Load From Saved Resume Analyses (Optional)
            </label>
            <select
              value={resumeId}
              onChange={(e) => handleResumeSelect(e.target.value)}
              className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-sm text-white focus:border-sky-500 focus:outline-none"
            >
              <option value="">-- Custom / Manual highlights below --</option>
              {savedResumes.map((res) => (
                <option key={res._id} value={res._id}>
                  {res.originalFileName} ({res.jobRole} • ATS {res.overallScore}/100)
                </option>
              ))}
            </select>
          </div>
        )}

        {/* Role & Difficulty */}
        <div className="grid gap-5 sm:grid-cols-3">
          <div className="sm:col-span-2">
            <label className="mb-1.5 block text-sm font-medium text-slate-300">
              Target Job Role
            </label>
            <input
              type="text"
              value={jobRole}
              onChange={(e) => setJobRole(e.target.value)}
              list="role-presets"
              placeholder="e.g., Backend Developer"
              className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-sm text-white focus:border-sky-500 focus:outline-none"
            />
            <datalist id="role-presets">
              {PRESET_ROLES.map((role) => (
                <option key={role} value={role} />
              ))}
            </datalist>
          </div>

          <div>
            <label className="mb-1.5 block text-sm font-medium text-slate-300">
              Starting Difficulty
            </label>
            <select
              value={difficulty}
              onChange={(e) => setDifficulty(e.target.value)}
              className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-sm text-white focus:border-sky-500 focus:outline-none"
            >
              <option value="easy">Easy</option>
              <option value="medium">Medium (Adaptive)</option>
              <option value="hard">Hard</option>
            </select>
          </div>
        </div>

        <div className="grid gap-5 sm:grid-cols-2">
          <div>
            <label className="mb-1.5 block text-sm font-medium text-slate-300">
              Core Questions: <span className="text-sky-400">{maxQuestions}</span>
            </label>
            <input
              type="range"
              min="1"
              max="6"
              value={maxQuestions}
              onChange={(e) => setMaxQuestions(Number(e.target.value))}
              className="w-full accent-sky-500"
            />
            <p className="mt-1 text-xs text-slate-500">
              Plus up to 2 adaptive follow-ups per topic when helpful.
            </p>
          </div>

          <div className="flex items-center justify-between rounded-xl border border-slate-800 bg-slate-950/70 px-4 py-3">
            <div className="flex items-center gap-3">
              <Video className="h-5 w-5 text-violet-400" />
              <div>
                <div className="text-sm font-medium text-white">Enable Webcam Preview</div>
                <div className="text-xs text-slate-400">Practice eye contact while speaking</div>
              </div>
            </div>
            <input
              type="checkbox"
              checked={enableWebcam}
              onChange={(e) => setEnableWebcam(e.target.checked)}
              className="h-4 w-4 accent-violet-500"
            />
          </div>
        </div>

        <div>
          <label className="mb-1.5 block text-sm font-medium text-slate-300">
            Skills / Resume Highlights (Tailors AI Questions)
          </label>
          <textarea
            rows={2}
            value={resumeSummary}
            onChange={(e) => setResumeSummary(e.target.value)}
            placeholder="List key skills, projects, or stack..."
            className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-sm text-white focus:border-sky-500 focus:outline-none"
          />
        </div>

        <div className="flex flex-wrap items-center justify-between gap-4 border-t border-slate-800 pt-4">
          <div className="flex items-center gap-2 text-xs text-slate-400">
            <Mic className="h-4 w-4 text-emerald-400" />
            {isServiceOffline
              ? 'Waiting for FastAPI server on http://127.0.0.1:8000...'
              : isOllamaOffline
                ? "Waiting for Ollama LLM on http://127.0.0.1:11434 (run 'ollama serve')..."
                : user
                  ? `Signed in as ${user.name} — report will save to MongoDB.`
                  : 'Browser will ask for microphone access when starting.'}
          </div>
          <button
            type="submit"
            disabled={isStartBlocked}
            className={`inline-flex items-center gap-2 rounded-xl px-6 py-3 text-sm font-semibold transition ${
              isStartBlocked
                ? 'cursor-not-allowed border border-slate-700 bg-slate-800 text-slate-400'
                : 'bg-sky-400 text-slate-950 shadow-lg shadow-sky-500/20 hover:bg-sky-300'
            }`}
          >
            <Play className="h-4 w-4 fill-current" />
            {isServiceOffline
              ? 'Waiting for AI Server (Port 8000)'
              : isOllamaOffline
                ? "Waiting for Ollama ('ollama serve')"
                : mode === 'real'
                  ? 'Enter Pre-Interview Check-In'
                  : 'Start Voice Interview'}
          </button>
        </div>
      </form>
    </div>
  )
}
