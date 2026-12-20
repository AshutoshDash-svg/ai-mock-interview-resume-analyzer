import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  AlertCircle,
  CheckCircle2,
  FileText,
  Loader2,
  Mic,
  Sparkles,
  Trash2,
  Upload,
} from 'lucide-react'
import { AuthGateCard } from '../components/AuthGateCard'
import { apiClient } from '../config/api'
import { useAuth } from '../context/AuthContext'

export function ResumeAnalyzerPage() {
  const { user, loading: authLoading } = useAuth()
  const navigate = useNavigate()

  const [file, setFile] = useState(null)
  const [jobRole, setJobRole] = useState('Software Engineer')
  const [jobDescription, setJobDescription] = useState('')
  const [analyzing, setAnalyzing] = useState(false)
  const [error, setError] = useState('')
  const [resumes, setResumes] = useState([])
  const [selectedResume, setSelectedResume] = useState(null)

  useEffect(() => {
    if (!user) return
    let active = true
    apiClient
      .get('/api/resumes')
      .then((res) => {
        if (!active) return
        const list = res.data.resumes || []
        setResumes(list)
        if (list.length > 0) setSelectedResume(list[0])
      })
      .catch(() => {})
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
        title="Sign In to Analyze & Save Resumes"
        subtitle="Your PDF resumes and ATS scores are stored securely in your local MongoDB database."
      />
    )
  }

  const handleUpload = async (e) => {
    e.preventDefault()
    if (!file) {
      setError('Please select a PDF resume file first.')
      return
    }
    setError('')
    setAnalyzing(true)

    try {
      const formData = new FormData()
      formData.append('resume', file)
      formData.append('jobRole', jobRole.trim() || user.targetRole || 'Software Engineer')
      formData.append('jobDescription', jobDescription.trim())

      const res = await apiClient.post('/api/resumes/analyze', formData)
      const saved = res.data.resume
      setResumes((prev) => [saved, ...prev])
      setSelectedResume(saved)
      setFile(null)
    } catch (err) {
      setError(
        err.response?.data?.error ||
          'Resume analysis failed. Make sure Express (5000) and FastAPI (8000) are running.',
      )
    } finally {
      setAnalyzing(false)
    }
  }

  const handleDelete = async (id) => {
    try {
      await apiClient.delete(`/api/resumes/${id}`)
      setResumes((prev) => {
        const next = prev.filter((item) => item._id !== id)
        if (selectedResume?._id === id) {
          setSelectedResume(next[0] || null)
        }
        return next
      })
    } catch {
      setError('Could not delete resume.')
    }
  }

  const startTailoredInterview = (resume) => {
    navigate('/', {
      state: {
        resumeId: resume._id,
        jobRole: resume.jobRole,
        resumeSummary: resume.interviewResumeSummary,
        fileName: resume.originalFileName,
      },
    })
  }

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left: Upload Form + Saved Resumes */}
        <div className="space-y-5 lg:col-span-5">
          <form
            onSubmit={handleUpload}
            className="space-y-4 rounded-2xl border border-slate-800 bg-slate-900/80 p-6"
          >
            <div>
              <h1 className="text-xl font-bold text-white">Resume ATS Analyzer</h1>
              <p className="mt-1 text-xs text-slate-400">
                Upload a text-based PDF resume to extract skills and get a transparent 0–100 score.
              </p>
            </div>

            {error && (
              <div className="flex items-start gap-2 rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-200">
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                <span>{error}</span>
              </div>
            )}

            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-300">
                Target Job Role
              </label>
              <input
                type="text"
                value={jobRole}
                onChange={(e) => setJobRole(e.target.value)}
                placeholder="e.g., Python Backend Developer"
                className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-sm text-white focus:border-sky-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-300">
                Job Description (Optional — improves skill &amp; semantic match)
              </label>
              <textarea
                rows={3}
                value={jobDescription}
                onChange={(e) => setJobDescription(e.target.value)}
                placeholder="Paste job requirements here..."
                className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-sm text-white focus:border-sky-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed border-slate-700 bg-slate-950/70 px-4 py-5 text-center transition hover:border-sky-500">
                <Upload className="h-6 w-6 text-sky-400" />
                <span className="mt-2 text-xs font-medium text-slate-200">
                  {file ? file.name : 'Choose PDF Resume (max 5 MB)'}
                </span>
                <input
                  type="file"
                  accept="application/pdf,.pdf"
                  className="hidden"
                  onChange={(e) => setFile(e.target.files?.[0] || null)}
                />
              </label>
            </div>

            <button
              type="submit"
              disabled={analyzing}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-sky-400 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-sky-300 disabled:opacity-50"
            >
              {analyzing ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Sparkles className="h-4 w-4" />
              )}
              {analyzing ? 'Analyzing PDF with NLP...' : 'Analyze Resume'}
            </button>
          </form>

          {/* Saved Resumes List */}
          <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5">
            <h2 className="text-sm font-semibold text-white">
              Saved Analyses ({resumes.length})
            </h2>
            {resumes.length === 0 ? (
              <p className="mt-3 text-xs text-slate-500">
                No resumes uploaded yet. Analyze your first PDF above!
              </p>
            ) : (
              <div className="mt-3 space-y-2">
                {resumes.map((item) => (
                  <div
                    key={item._id}
                    className={`flex items-center justify-between rounded-xl border p-3 transition ${
                      selectedResume?._id === item._id
                        ? 'border-sky-500/50 bg-sky-500/10'
                        : 'border-slate-800 bg-slate-950/60 hover:border-slate-700'
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => setSelectedResume(item)}
                      className="flex-1 text-left"
                    >
                      <div className="flex items-center gap-2 text-xs font-semibold text-white">
                        <FileText className="h-3.5 w-3.5 text-sky-400" />
                        <span className="truncate">{item.originalFileName}</span>
                      </div>
                      <div className="mt-1 text-[11px] text-slate-400">
                        {item.jobRole} • Score:{' '}
                        <span className="font-semibold text-emerald-400">
                          {item.overallScore}/100
                        </span>
                      </div>
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDelete(item._id)}
                      className="rounded-lg p-1.5 text-slate-500 hover:bg-rose-500/10 hover:text-rose-400"
                      title="Delete resume"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Right: Detailed ATS Breakdown */}
        <div className="lg:col-span-7">
          {!selectedResume ? (
            <div className="flex h-full min-h-[420px] flex-col items-center justify-center rounded-2xl border border-slate-800 bg-slate-900/60 p-8 text-center">
              <FileText className="h-10 w-10 text-slate-600" />
              <h3 className="mt-3 text-base font-semibold text-slate-300">
                Upload a PDF to See Your Transparent ATS Score
              </h3>
              <p className="mt-1 max-w-md text-xs text-slate-500">
                We score Skill Match (40 pts), Semantic Meaning Alignment via MiniLM (35 pts), and
                Structure &amp; Impact (25 pts).
              </p>
            </div>
          ) : (
            <div className="space-y-5 rounded-2xl border border-slate-800 bg-slate-900/80 p-6">
              <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-800 pb-4">
                <div>
                  <div className="text-xs font-semibold uppercase tracking-wider text-sky-400">
                    ATS Compatibility Report
                  </div>
                  <h2 className="mt-1 text-xl font-bold text-white">
                    {selectedResume.originalFileName}
                  </h2>
                  <p className="text-xs text-slate-400">Target Role: {selectedResume.jobRole}</p>
                </div>

                <div className="rounded-2xl border border-emerald-500/30 bg-emerald-500/10 px-5 py-3 text-center">
                  <div className="text-[11px] uppercase text-emerald-300">ATS Score</div>
                  <div className="text-3xl font-extrabold text-white">
                    {selectedResume.overallScore}
                    <span className="text-sm font-normal text-slate-400"> / 100</span>
                  </div>
                </div>
              </div>

              {/* Transparent Score Bars */}
              <div className="grid gap-3 sm:grid-cols-3">
                {[
                  {
                    label: 'Skill Match',
                    val: selectedResume.breakdown?.skillMatchScore ?? 0,
                    max: 40,
                  },
                  {
                    label: `Semantic Match (cos ${selectedResume.breakdown?.cosineSimilarityRaw ?? 0})`,
                    val: selectedResume.breakdown?.semanticSimilarityScore ?? 0,
                    max: 35,
                  },
                  {
                    label: 'Structure & Impact',
                    val: selectedResume.breakdown?.completenessScore ?? 0,
                    max: 25,
                  },
                ].map((metric) => (
                  <div
                    key={metric.label}
                    className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5"
                  >
                    <div className="flex justify-between text-xs text-slate-300">
                      <span className="truncate">{metric.label}</span>
                      <span className="font-semibold text-white">
                        {metric.val}/{metric.max}
                      </span>
                    </div>
                    <div className="mt-2 h-2 overflow-hidden rounded-full bg-slate-800">
                      <div
                        className="h-full rounded-full bg-sky-500"
                        style={{
                          width: `${Math.min(100, (metric.val / metric.max) * 100)}%`,
                        }}
                      />
                    </div>
                  </div>
                ))}
              </div>

              {/* Matched vs Missing Skills */}
              <div className="grid gap-4 sm:grid-cols-2">
                <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4">
                  <div className="text-xs font-semibold text-emerald-300">
                    Matched Target Skills ({selectedResume.matchedSkills?.length || 0})
                  </div>
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {selectedResume.matchedSkills?.length ? (
                      selectedResume.matchedSkills.map((s) => (
                        <span
                          key={s}
                          className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-xs text-emerald-200"
                        >
                          {s}
                        </span>
                      ))
                    ) : (
                      <span className="text-xs text-slate-500">None matched yet</span>
                    )}
                  </div>
                </div>

                <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4">
                  <div className="text-xs font-semibold text-amber-300">
                    Missing Target Skills ({selectedResume.missingSkills?.length || 0})
                  </div>
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {selectedResume.missingSkills?.length ? (
                      selectedResume.missingSkills.map((s) => (
                        <span
                          key={s}
                          className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 text-xs text-amber-200"
                        >
                          {s}
                        </span>
                      ))
                    ) : (
                      <span className="flex items-center gap-1 text-xs text-emerald-300">
                        <CheckCircle2 className="h-3.5 w-3.5" /> All target skills present!
                      </span>
                    )}
                  </div>
                </div>
              </div>

              {/* Extracted Sections */}
              <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4 text-xs space-y-2">
                <div className="font-semibold text-slate-200">Extracted Resume Profile</div>
                <div className="text-slate-400">
                  <strong>All Detected Skills:</strong>{' '}
                  {selectedResume.parsedData?.skills?.join(', ') || 'None detected'}
                </div>
                {selectedResume.parsedData?.education?.length > 0 && (
                  <div className="text-slate-400">
                    <strong>Education:</strong>{' '}
                    {selectedResume.parsedData.education.slice(0, 3).join(' • ')}
                  </div>
                )}
                {selectedResume.parsedData?.projects?.length > 0 && (
                  <div className="text-slate-400">
                    <strong>Projects:</strong>{' '}
                    {selectedResume.parsedData.projects.slice(0, 3).join(' • ')}
                  </div>
                )}
              </div>

              {/* Suggestions */}
              <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4">
                <div className="text-xs font-semibold text-sky-300">
                  Actionable Improvement Suggestions
                </div>
                <ul className="mt-2 list-disc space-y-1.5 pl-4 text-xs text-slate-300">
                  {(selectedResume.suggestions || []).map((tip, idx) => (
                    <li key={idx}>{tip}</li>
                  ))}
                </ul>
              </div>

              <div className="flex justify-end border-t border-slate-800 pt-4">
                <button
                  type="button"
                  onClick={() => startTailoredInterview(selectedResume)}
                  className="inline-flex items-center gap-2 rounded-xl bg-emerald-500 px-5 py-2.5 text-sm font-semibold text-slate-950 hover:bg-emerald-400"
                >
                  <Mic className="h-4 w-4" />
                  Start Voice Interview With This Resume
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
