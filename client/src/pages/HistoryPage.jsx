import { useEffect, useState } from 'react'
import { Award, BarChart3, Clock, Mic, Trash2 } from 'lucide-react'
import { AuthGateCard } from '../components/AuthGateCard'
import { FinalReportView } from '../components/FinalReportView'
import { apiClient } from '../config/api'
import { useAuth } from '../context/AuthContext'

function toReportViewShape(session) {
  return {
    job_role: session.jobRole,
    mode: session.mode,
    total_turns: session.totalTurns,
    final_difficulty: session.finalDifficulty,
    average_scores: session.averageScores || {},
    speech_summary: session.speechSummary || {},
    vision_summary: session.visionSummary || {},
    hiring_verdict: session.hiringVerdict || null,
    communication_analysis: session.communicationAnalysis || null,
    question_reviews: session.questionReviews || [],
    mistakes_to_review: session.mistakesToReview || [],
    missing_concepts_to_study: session.missingConceptsToStudy || [],
  }
}

export function HistoryPage() {
  const { user, loading: authLoading } = useAuth()
  const [sessions, setSessions] = useState([])
  const [stats, setStats] = useState(null)
  const [selected, setSelected] = useState(null)
  const [loadedUserId, setLoadedUserId] = useState(null)

  useEffect(() => {
    if (!user) return
    let active = true
    apiClient
      .get('/api/interviews')
      .then((res) => {
        if (!active) return
        const list = res.data.sessions || []
        setSessions(list)
        setStats(res.data.stats || null)
        setSelected(list[0] || null)
      })
      .catch(() => {})
      .finally(() => {
        if (active) setLoadedUserId(user.id)
      })
    return () => {
      active = false
    }
  }, [user])

  if (authLoading) {
    return (
      <div className="py-16 text-center text-sm text-slate-400">Checking account session...</div>
    )
  }

  if (!user) {
    return (
      <AuthGateCard
        title="Sign In to View Your Interview History"
        subtitle="Track score progression, speaking pace (WPM), and past feedback saved in MongoDB."
      />
    )
  }

  const loading = loadedUserId !== user.id

  const handleDelete = async (id) => {
    try {
      await apiClient.delete(`/api/interviews/${id}`)
      setSessions((prev) => {
        const next = prev.filter((item) => item._id !== id)
        if (selected?._id === id) setSelected(next[0] || null)
        return next
      })
    } catch {
      // Ignore transient failure
    }
  }

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      {/* KPI Overview */}
      <div className="grid gap-4 sm:grid-cols-4">
        <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-4">
          <div className="flex items-center gap-2 text-xs text-slate-400">
            <Clock className="h-4 w-4 text-sky-400" />
            Total Interviews
          </div>
          <div className="mt-1 text-2xl font-bold text-white">
            {stats?.totalInterviews ?? sessions.length}
          </div>
        </div>
        <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-4">
          <div className="flex items-center gap-2 text-xs text-slate-400">
            <BarChart3 className="h-4 w-4 text-emerald-400" />
            Average Score
          </div>
          <div className="mt-1 text-2xl font-bold text-emerald-400">
            {stats?.averageOverallScore ?? 0} <span className="text-xs text-slate-400">/ 10</span>
          </div>
        </div>
        <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-4">
          <div className="flex items-center gap-2 text-xs text-slate-400">
            <Award className="h-4 w-4 text-amber-400" />
            Best Score
          </div>
          <div className="mt-1 text-2xl font-bold text-amber-300">
            {stats?.bestOverallScore ?? 0} <span className="text-xs text-slate-400">/ 10</span>
          </div>
        </div>
        <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-4">
          <div className="flex items-center gap-2 text-xs text-slate-400">
            <Mic className="h-4 w-4 text-violet-400" />
            Avg Speaking Pace
          </div>
          <div className="mt-1 text-2xl font-bold text-violet-300">
            {stats?.averageWpm ?? 0} <span className="text-xs text-slate-400">WPM</span>
          </div>
        </div>
      </div>

      {loading ? (
        <div className="py-12 text-center text-sm text-slate-400">
          Loading saved sessions from MongoDB...
        </div>
      ) : sessions.length === 0 ? (
        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-10 text-center text-sm text-slate-400">
          No interviews saved yet. Complete a Voice Interview while signed in to see it tracked here!
        </div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-12">
          <div className="space-y-2 lg:col-span-4">
            <h2 className="text-sm font-semibold text-white">Past Sessions</h2>
            {sessions.map((item) => (
              <div
                key={item._id}
                className={`flex items-center justify-between rounded-xl border p-3.5 transition ${
                  selected?._id === item._id
                    ? 'border-sky-500/50 bg-sky-500/10'
                    : 'border-slate-800 bg-slate-900/80 hover:border-slate-700'
                }`}
              >
                <button
                  type="button"
                  onClick={() => setSelected(item)}
                  className="flex-1 text-left"
                >
                  <div className="text-sm font-semibold text-white">{item.jobRole}</div>
                  <div className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-slate-400">
                    <span className="capitalize">{item.mode}</span> •{' '}
                    <span className="font-semibold text-emerald-400">
                      {item.averageScores?.overall ?? 0}/10
                    </span>{' '}
                    • {new Date(item.createdAt).toLocaleDateString()}
                    {item.hiringVerdict?.decision && (
                      <span className="rounded-full border border-sky-500/30 bg-sky-500/10 px-2 py-0.5 text-[10px] font-medium text-sky-300">
                        {item.hiringVerdict.decision}
                      </span>
                    )}
                  </div>
                </button>
                <button
                  type="button"
                  onClick={() => handleDelete(item._id)}
                  className="rounded-lg p-1.5 text-slate-500 hover:bg-rose-500/10 hover:text-rose-400"
                  title="Delete session"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>

          <div className="lg:col-span-8">
            {selected && (
              <FinalReportView
                report={toReportViewShape(selected)}
                saveStatus="saved"
              />
            )}
          </div>
        </div>
      )}
    </div>
  )
}
