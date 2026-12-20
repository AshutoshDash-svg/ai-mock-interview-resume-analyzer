import { useState } from 'react'
import {
  AlertTriangle,
  Award,
  BookOpen,
  Briefcase,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Database,
  Eye,
  MessageSquare,
  RotateCcw,
  Target,
} from 'lucide-react'

const RUBRIC_ITEMS = [
  { key: 'technical_correctness', label: 'Technical Correctness (30%)' },
  { key: 'conceptual_understanding', label: 'Conceptual Understanding (25%)' },
  { key: 'relevance', label: 'Relevance (15%)' },
  { key: 'completeness', label: 'Completeness (15%)' },
  { key: 'communication_quality', label: 'Communication Quality (15%)' },
]

function getVerdictTheme(decision) {
  switch (decision) {
    case 'Strong Hire':
      return {
        border: 'border-emerald-500/50 bg-emerald-950/30',
        badge: 'bg-emerald-500 text-slate-950',
        accent: 'text-emerald-300',
      }
    case 'Hired':
      return {
        border: 'border-sky-500/50 bg-sky-950/30',
        badge: 'bg-sky-400 text-slate-950',
        accent: 'text-sky-300',
      }
    case 'Borderline - Needs Improvement':
      return {
        border: 'border-amber-500/50 bg-amber-950/30',
        badge: 'bg-amber-400 text-slate-950',
        accent: 'text-amber-300',
      }
    default:
      return {
        border: 'border-rose-500/50 bg-rose-950/30',
        badge: 'bg-rose-500 text-white',
        accent: 'text-rose-300',
      }
  }
}

export function FinalReportView({ report, onRestart, saveStatus = 'guest' }) {
  const [expandedTurn, setExpandedTurn] = useState(0)

  const scores = report.average_scores || {}
  const speech = report.speech_summary || {}
  const vision = report.vision_summary || {}
  const overall = scores.overall ?? 0
  const verdict = report.hiring_verdict?.decision ? report.hiring_verdict : null
  const comm = report.communication_analysis?.talking_style
    ? report.communication_analysis
    : null
  const reviews = Array.isArray(report.question_reviews) ? report.question_reviews : []
  const verdictTheme = verdict ? getVerdictTheme(verdict.decision) : null

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      {/* Header Summary Card */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-800 bg-slate-900/90 p-6">
        <div>
          <div className="inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-sky-400">
            <Award className="h-4 w-4" />
            Interview Performance Report
          </div>
          <h2 className="mt-1 text-2xl font-bold text-white">
            {report.job_role} ({report.mode} mode)
          </h2>
          <div className="mt-1.5 flex flex-wrap items-center gap-3 text-sm text-slate-400">
            <span>
              Turns Completed: {report.total_turns} | Final Difficulty:{' '}
              <span className="capitalize text-slate-200">{report.final_difficulty}</span>
            </span>
            {saveStatus === 'saved' && (
              <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-0.5 text-xs text-emerald-300">
                <Database className="h-3 w-3" />
                Saved in MongoDB
              </span>
            )}
            {saveStatus === 'saving' && (
              <span className="text-xs text-amber-300">Saving report to MongoDB...</span>
            )}
            {saveStatus === 'guest' && (
              <span className="text-xs text-slate-500">
                Guest session (sign in to save history)
              </span>
            )}
          </div>
        </div>

        <div className="rounded-2xl border border-sky-500/30 bg-sky-500/10 px-6 py-4 text-center">
          <div className="text-xs uppercase text-sky-300">Weighted Overall</div>
          <div className="mt-1 text-3xl font-extrabold text-white">
            {overall} <span className="text-base font-normal text-slate-400">/ 10</span>
          </div>
        </div>
      </div>

      {/* Real Mode Hiring Decision & Reason Breakdown */}
      {verdict && verdictTheme && (
        <div className={`space-y-4 rounded-2xl border p-6 ${verdictTheme.border}`}>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <Briefcase className={`h-5 w-5 ${verdictTheme.accent}`} />
              <div>
                <div className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Final Hiring Decision
                </div>
                <div className="text-lg font-bold text-white">
                  Panel Verdict &amp; Improvement Roadmap
                </div>
              </div>
            </div>
            <span className={`rounded-full px-4 py-1.5 text-sm font-bold ${verdictTheme.badge}`}>
              {verdict.decision}
            </span>
          </div>

          <p className="text-sm leading-relaxed text-slate-200">{verdict.summary}</p>

          <div className="grid gap-4 md:grid-cols-3">
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4">
              <div className="text-xs font-semibold uppercase tracking-wide text-sky-300">
                Reasons Behind Decision
              </div>
              <ul className="mt-2 list-disc space-y-1.5 pl-4 text-xs leading-relaxed text-slate-300">
                {(verdict.decision_reasons || []).map((reason, idx) => (
                  <li key={idx}>{reason}</li>
                ))}
              </ul>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4">
              <div className="text-xs font-semibold uppercase tracking-wide text-rose-300">
                Key Weak Areas
              </div>
              <ul className="mt-2 list-disc space-y-1.5 pl-4 text-xs leading-relaxed text-slate-300">
                {(verdict.weak_areas || []).map((area, idx) => (
                  <li key={idx}>{area}</li>
                ))}
              </ul>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4">
              <div className="text-xs font-semibold uppercase tracking-wide text-emerald-300">
                How to Improve Next
              </div>
              <ul className="mt-2 list-disc space-y-1.5 pl-4 text-xs leading-relaxed text-slate-300">
                {(verdict.improvement_plan || []).map((step, idx) => (
                  <li key={idx}>{step}</li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      )}

      {/* Rubric Breakdown + Speech Delivery */}
      <div className="grid gap-6 md:grid-cols-2">
        <div className="space-y-4 rounded-2xl border border-slate-800 bg-slate-900/80 p-6">
          <h3 className="text-base font-semibold text-white">Rubric Breakdown</h3>
          <div className="space-y-3">
            {RUBRIC_ITEMS.map(({ key, label }) => {
              const val = Number(scores[key] ?? 0)
              const pct = Math.min(100, Math.max(0, val * 10))
              return (
                <div key={key}>
                  <div className="mb-1 flex justify-between text-xs text-slate-300">
                    <span>{label}</span>
                    <span className="font-semibold text-white">{val} / 10</span>
                  </div>
                  <div className="h-2 overflow-hidden rounded-full bg-slate-800">
                    <div
                      className="h-full rounded-full bg-sky-500"
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                </div>
              )
            })}
          </div>
        </div>

        <div className="space-y-4 rounded-2xl border border-slate-800 bg-slate-900/80 p-6">
          <h3 className="text-base font-semibold text-white">
            Speech &amp; Audio Clarity (Whisper + Librosa)
          </h3>
          <div className="grid grid-cols-2 gap-3">
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5">
              <div className="text-xs text-slate-400">Average Pace</div>
              <div className="mt-1 text-2xl font-bold text-emerald-400">
                {speech.average_wpm ?? 0} <span className="text-xs font-normal">WPM</span>
              </div>
              <div className="mt-1 text-[11px] text-slate-500">Target ideal: 120–160 WPM</div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5">
              <div className="text-xs text-slate-400">Fillers / Hesitation Pauses</div>
              <div className="mt-1 text-2xl font-bold text-amber-400">
                {speech.total_filler_words ?? 0}{' '}
                <span className="text-xs font-normal text-slate-400">
                  / {speech.total_pauses ?? 0} pauses
                </span>
              </div>
              <div className="mt-1 text-[11px] text-slate-500">
                Across {speech.spoken_turns ?? 0} spoken turn(s)
              </div>
            </div>
          </div>

          {speech.spoken_turns > 0 && (
            <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3 text-xs text-slate-300 space-y-1">
              <div>
                <strong>Delivery Clarity:</strong> {speech.clarity_summary || 'Measured'} (Speech
                ratio: {speech.avg_speech_ratio_pct ?? 0}% | Pitch variation:{' '}
                {speech.avg_pitch_std_hz ?? 0} Hz)
              </div>
              {speech.filler_breakdown && Object.keys(speech.filler_breakdown).length > 0 && (
                <div>
                  <strong>Detected Fillers:</strong>{' '}
                  {Object.entries(speech.filler_breakdown)
                    .map(([word, count]) => `"${word}" (${count})`)
                    .join(', ')}
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Computer Vision Engagement Card */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-base font-semibold text-violet-300">
            <Eye className="h-4 w-4" />
            Visual Engagement Estimate (OpenCV + MediaPipe)
          </div>
          <span className="text-xs text-slate-500">
            Sampled {vision.frames_analyzed ?? 0} webcam frame(s) ({vision.engine_used || 'none'})
          </span>
        </div>

        {(vision.frames_analyzed ?? 0) === 0 ? (
          <p className="mt-2 text-xs text-slate-400">
            No webcam frames were analyzed during this session (camera off or unavailable).
          </p>
        ) : (
          <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4">
              <div className="text-xs text-slate-400">Face Presence</div>
              <div className="mt-1 text-2xl font-bold text-emerald-400">
                {vision.face_presence_pct ?? 0}%
              </div>
              <div className="mt-1 text-[11px] text-slate-500">Frames with face centered</div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4">
              <div className="text-xs text-slate-400">Camera / Screen Attention</div>
              <div className="mt-1 text-2xl font-bold text-sky-400">
                {vision.screen_attention_pct ?? 0}%
              </div>
              <div className="mt-1 text-[11px] text-slate-500">Head aligned toward camera</div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4">
              <div className="text-xs text-slate-400">Upright Posture</div>
              <div className="mt-1 text-2xl font-bold text-teal-300">
                {vision.posture_upright_pct ?? 0}%
              </div>
              <div className="mt-1 text-[11px] text-slate-500">Centered head &amp; low tilt</div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4">
              <div className="text-xs text-slate-400">Avg Head Turn</div>
              <div className="mt-1 text-2xl font-bold text-violet-300">
                {vision.avg_head_turn_deg ?? 0}°
              </div>
              <div className="mt-1 text-[11px] text-slate-500">Lower = steadier eye contact</div>
            </div>
          </div>
        )}
      </div>

      {/* Real Mode Communication & Talking-Style Feedback */}
      {comm && (
        <div className="space-y-4 rounded-2xl border border-slate-800 bg-slate-900/85 p-6">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-base font-semibold text-sky-300">
              <MessageSquare className="h-4 w-4" />
              Communication &amp; Talking-Style Analysis
            </div>
            <span className="rounded-full border border-sky-500/30 bg-sky-500/10 px-3 py-1 text-xs font-medium text-sky-200">
              {comm.talking_style}
            </span>
          </div>

          <div className="grid gap-3 md:grid-cols-2">
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5 text-xs text-slate-300">
              <div className="font-semibold text-white">Tone &amp; Interview Presence</div>
              <p className="mt-1 leading-relaxed">{comm.tone_and_professionalism}</p>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5 text-xs text-slate-300">
              <div className="font-semibold text-white">Clarity &amp; Answer Structure</div>
              <p className="mt-1 leading-relaxed">{comm.clarity_and_structure}</p>
            </div>
          </div>

          <p className="text-xs leading-relaxed text-slate-300">{comm.delivery_feedback}</p>

          {comm.style_improvements?.length > 0 && (
            <div className="rounded-xl border border-emerald-500/20 bg-emerald-950/20 p-4">
              <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-emerald-300">
                <Target className="h-3.5 w-3.5" />
                Talking-Style Improvements
              </div>
              <ul className="mt-2 list-disc space-y-1 pl-4 text-xs text-slate-200">
                {comm.style_improvements.map((tip, idx) => (
                  <li key={idx}>{tip}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      {/* Mistakes & Missing Concepts */}
      <div className="grid gap-6 md:grid-cols-2">
        <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-6">
          <div className="flex items-center gap-2 text-base font-semibold text-rose-300">
            <AlertTriangle className="h-4 w-4" />
            Mistakes to Review
          </div>
          {report.mistakes_to_review?.length > 0 ? (
            <ul className="mt-3 list-disc space-y-2 pl-5 text-sm text-slate-300">
              {report.mistakes_to_review.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          ) : (
            <div className="mt-3 flex items-center gap-2 text-sm text-emerald-300">
              <CheckCircle2 className="h-4 w-4" />
              No factual errors flagged in this session!
            </div>
          )}
        </div>

        <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-6">
          <div className="flex items-center gap-2 text-base font-semibold text-amber-300">
            <BookOpen className="h-4 w-4" />
            Missing Concepts to Study
          </div>
          {report.missing_concepts_to_study?.length > 0 ? (
            <ul className="mt-3 list-disc space-y-2 pl-5 text-sm text-slate-300">
              {report.missing_concepts_to_study.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          ) : (
            <p className="mt-3 text-sm text-slate-400">
              All core concepts were covered.
            </p>
          )}
        </div>
      </div>

      {/* Per-Question Answer & Ideal Explanation Review */}
      {reviews.length > 0 && (
        <div className="space-y-3 rounded-2xl border border-slate-800 bg-slate-900/80 p-6">
          <h3 className="text-base font-semibold text-white">
            Question-by-Question Review ({reviews.length})
          </h3>
          <div className="space-y-2.5">
            {reviews.map((item, idx) => {
              const isOpen = expandedTurn === idx
              return (
                <div
                  key={item.turn_index ?? idx}
                  className="overflow-hidden rounded-xl border border-slate-800 bg-slate-950/70"
                >
                  <button
                    type="button"
                    onClick={() => setExpandedTurn(isOpen ? -1 : idx)}
                    className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left hover:bg-slate-900/70"
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded bg-slate-800 px-2 py-0.5 text-[11px] font-semibold text-sky-300">
                        {item.is_follow_up
                          ? `Q${item.core_question_number} Follow-Up`
                          : `Q${item.core_question_number || idx + 1}`}
                      </span>
                      <span className="text-sm font-medium text-white line-clamp-1">
                        {item.question_text}
                      </span>
                    </div>
                    <div className="flex shrink-0 items-center gap-2.5">
                      <span className="rounded-full border border-slate-700 bg-slate-900 px-2.5 py-0.5 text-xs font-semibold text-emerald-300">
                        {item.overall_score ?? 0} / 10
                      </span>
                      {isOpen ? (
                        <ChevronUp className="h-4 w-4 text-slate-400" />
                      ) : (
                        <ChevronDown className="h-4 w-4 text-slate-400" />
                      )}
                    </div>
                  </button>

                  {isOpen && (
                    <div className="space-y-2.5 border-t border-slate-800 px-4 py-3.5 text-xs leading-relaxed">
                      <div>
                        <strong className="text-slate-400">Your Answer:</strong>{' '}
                        <span className="text-slate-200">{item.user_transcript}</span>
                      </div>
                      {item.incorrect_statements?.length > 0 && (
                        <div className="text-rose-300">
                          <strong>Incorrect Statements:</strong>{' '}
                          {item.incorrect_statements.join('; ')}
                        </div>
                      )}
                      {item.missing_concepts?.length > 0 && (
                        <div className="text-amber-200">
                          <strong>Missing Concepts:</strong> {item.missing_concepts.join('; ')}
                        </div>
                      )}
                      {item.ideal_explanation && (
                        <div className="rounded-lg border border-emerald-500/20 bg-emerald-950/20 p-2.5 text-emerald-100">
                          <strong>Ideal Answer Takeaway:</strong> {item.ideal_explanation}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        </div>
      )}

      {onRestart && (
        <div className="flex justify-end">
          <button
            type="button"
            onClick={onRestart}
            className="inline-flex items-center gap-2 rounded-xl bg-sky-500 px-6 py-3 text-sm font-semibold text-slate-950 hover:bg-sky-400"
          >
            <RotateCcw className="h-4 w-4" />
            Start Another Mock Interview
          </button>
        </div>
      )}
    </div>
  )
}
