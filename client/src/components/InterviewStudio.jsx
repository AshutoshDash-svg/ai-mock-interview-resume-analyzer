import { useEffect, useRef, useState } from 'react'
import {
  Activity,
  AlertCircle,
  Clock,
  Eye,
  Loader2,
  Mic,
  Pause,
  PhoneOff,
  Play,
  Send,
  Square,
  Volume2,
  VideoOff,
} from 'lucide-react'
import { useWebcamSampler } from '../hooks/useWebcamSampler'

const STATE_LABELS = {
  IDLE: { label: 'Connecting...', color: 'bg-slate-700 text-slate-200' },
  AI_ASKING: { label: 'AI Speaking', color: 'bg-violet-500/20 text-violet-300 border-violet-500/40' },
  WAITING_FOR_USER: { label: 'Your Turn to Answer', color: 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40' },
  USER_SPEAKING: { label: 'Recording Answer...', color: 'bg-rose-500/20 text-rose-300 border-rose-500/40' },
  PROCESSING_TURN: { label: 'Transcribing & Evaluating...', color: 'bg-amber-500/20 text-amber-300 border-amber-500/40' },
  PAUSED: { label: 'Interview Paused', color: 'bg-amber-500/15 text-amber-200 border-amber-500/40' },
  COMPLETED: { label: 'Interview Completed', color: 'bg-sky-500/20 text-sky-300 border-sky-500/40' },
}

function formatTimer(seconds) {
  const mins = String(Math.floor(seconds / 60)).padStart(2, '0')
  const secs = String(seconds % 60).padStart(2, '0')
  return `${mins}:${secs}`
}

export function InterviewStudio({ interview }) {
  const videoRef = useRef(null)
  const chatEndRef = useRef(null)
  const [textDraft, setTextDraft] = useState('')

  const {
    connectionStatus,
    ollamaOnline,
    interviewState,
    sessionConfig,
    currentQuestion,
    difficulty,
    isFollowUp,
    messages,
    practiceFeedback,
    errorMessage,
    noticeMessage,
    isAiSpeaking,
    audioPlayBlocked,
    isRecording,
    recordingSeconds,
    elapsedSeconds,
    questionMeta,
    liveTranscript,
    mediaStream,
    micAvailable,
    visionStatus,
    startRecording,
    stopAndSubmitRecording,
    pauseInterview,
    resumeInterview,
    playPendingAiAudio,
    skipAudioPlayback,
    submitTextAnswer,
    sendVideoFrame,
    replayLastQuestion,
    endInterviewEarly,
    resetInterview,
  } = interview

  useEffect(() => {
    if (videoRef.current) {
      videoRef.current.srcObject = mediaStream || null
    }
  }, [mediaStream])

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, practiceFeedback, liveTranscript])

  const hasVideo = Boolean(mediaStream && mediaStream.getVideoTracks().length > 0)

  useWebcamSampler({ videoRef, hasVideo, interviewState, sendVideoFrame })

  const badge = STATE_LABELS[interviewState] || STATE_LABELS.IDLE
  const isPaused = interviewState === 'PAUSED'
  const canPauseResume =
    interviewState === 'AI_ASKING' ||
    interviewState === 'WAITING_FOR_USER' ||
    interviewState === 'USER_SPEAKING' ||
    interviewState === 'PAUSED'
  const canAnswer =
    interviewState === 'WAITING_FOR_USER' || interviewState === 'USER_SPEAKING'

  const handleTextSubmit = (e) => {
    e.preventDefault()
    if (!textDraft.trim() || !canAnswer || isRecording) return
    submitTextAnswer(textDraft)
    setTextDraft('')
  }

  return (
    <div className="mx-auto max-w-6xl space-y-5">
      {/* Top Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-800 bg-slate-900/80 px-5 py-3.5">
        <div className="flex flex-wrap items-center gap-2.5">
          <span className="text-sm font-semibold text-white">
            {sessionConfig?.jobRole}
          </span>
          <span
            className={`rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${
              sessionConfig?.mode === 'practice'
                ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300'
                : 'border-sky-500/40 bg-sky-500/15 text-sky-300'
            }`}
          >
            {sessionConfig?.mode} mode
          </span>
          <span className="rounded-full border border-slate-700 bg-slate-800 px-2.5 py-0.5 text-xs capitalize text-slate-300">
            Q {questionMeta?.current ?? 1}/{questionMeta?.total ?? sessionConfig?.maxQuestions} • {difficulty}
          </span>
          {isFollowUp && (
            <span className="rounded-full border border-amber-500/40 bg-amber-500/15 px-2.5 py-0.5 text-xs text-amber-300">
              Follow-Up
            </span>
          )}
          <span className="inline-flex items-center gap-1 rounded-full border border-slate-700 bg-slate-950/70 px-2.5 py-0.5 text-xs text-slate-300">
            <Clock className="h-3 w-3 text-sky-400" />
            {formatTimer(elapsedSeconds)}
          </span>
          <span
            className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${
              connectionStatus === 'connected' && ollamaOnline
                ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                : 'border-amber-500/30 bg-amber-500/10 text-amber-200'
            }`}
          >
            <Activity className="h-3 w-3" />
            {connectionStatus !== 'connected'
              ? 'WS Disconnected'
              : ollamaOnline
                ? 'Ollama Online'
                : 'Ollama Offline'}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <span className={`rounded-full border px-3 py-1 text-xs font-medium ${badge.color}`}>
            {badge.label}
          </span>
          {canPauseResume && (
            <button
              type="button"
              onClick={isPaused ? resumeInterview : pauseInterview}
              className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium ${
                isPaused
                  ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-200 hover:bg-emerald-500/25'
                  : 'border-amber-500/40 bg-amber-500/10 text-amber-200 hover:bg-amber-500/20'
              }`}
            >
              {isPaused ? <Play className="h-3.5 w-3.5" /> : <Pause className="h-3.5 w-3.5" />}
              {isPaused ? 'Resume' : 'Pause'}
            </button>
          )}
          <button
            type="button"
            onClick={endInterviewEarly}
            className="inline-flex items-center gap-1.5 rounded-xl border border-rose-500/40 bg-rose-500/10 px-3 py-1.5 text-xs font-medium text-rose-300 hover:bg-rose-500/20"
          >
            <PhoneOff className="h-3.5 w-3.5" />
            End Session
          </button>
        </div>
      </div>

      {audioPlayBlocked && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-violet-500/40 bg-violet-500/15 px-4 py-3 text-sm text-violet-100">
          <span>Browser paused autoplay audio. Click to hear your interviewer&apos;s question before speaking:</span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={playPendingAiAudio}
              className="inline-flex items-center gap-1.5 rounded-lg bg-violet-500 px-3 py-1.5 text-xs font-semibold text-white hover:bg-violet-400"
            >
              <Volume2 className="h-3.5 w-3.5" />
              Play Question Audio
            </button>
            <button
              type="button"
              onClick={skipAudioPlayback}
              className="rounded-lg border border-violet-400/40 px-3 py-1.5 text-xs font-medium text-violet-200 hover:bg-violet-500/20"
            >
              Skip &amp; Answer
            </button>
          </div>
        </div>
      )}

      {errorMessage && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{errorMessage}</span>
          </div>
          <button
            type="button"
            onClick={resetInterview}
            className="rounded-lg border border-rose-400/40 bg-rose-500/20 px-3 py-1 text-xs font-semibold text-rose-100 hover:bg-rose-500/30"
          >
            Back to Setup
          </button>
        </div>
      )}

      {noticeMessage && (
        <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-2.5 text-sm text-amber-200">
          {noticeMessage}
        </div>
      )}

      {/* Split Studio Workspace */}
      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left: Webcam + Active Question + Voice Controls */}
        <div className="space-y-5 lg:col-span-5">
          <div className="relative aspect-video overflow-hidden rounded-2xl border border-slate-800 bg-slate-950">
            {hasVideo ? (
              <video
                ref={videoRef}
                autoPlay
                muted
                playsInline
                className="h-full w-full scale-x-[-1] object-cover"
              />
            ) : (
              <div className="flex h-full flex-col items-center justify-center gap-2 text-slate-500">
                <VideoOff className="h-8 w-8" />
                <span className="text-xs">Camera preview off or unavailable</span>
              </div>
            )}

            {hasVideo && visionStatus && (
              <div
                className={`absolute top-3 right-3 flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-medium shadow ${
                  !visionStatus.faceDetected
                    ? 'bg-rose-900/90 text-rose-200'
                    : visionStatus.lookingAtScreen
                      ? 'bg-emerald-900/90 text-emerald-200'
                      : 'bg-amber-900/90 text-amber-200'
                }`}
              >
                <Eye className="h-3 w-3" />
                {!visionStatus.faceDetected
                  ? 'Face Not Visible'
                  : visionStatus.lookingAtScreen
                    ? 'Camera Focused'
                    : 'Looking Away'}
              </div>
            )}

            {isAiSpeaking && (
              <div className="absolute bottom-3 left-3 flex items-center gap-2 rounded-full bg-violet-600/90 px-3 py-1 text-xs font-medium text-white shadow">
                <Volume2 className="h-3.5 w-3.5 animate-pulse" />
                AI Interviewer Speaking...
              </div>
            )}
            {isRecording && (
              <div className="absolute bottom-3 left-3 flex items-center gap-2 rounded-full bg-rose-600/90 px-3 py-1 text-xs font-medium text-white shadow">
                <span className="h-2 w-2 animate-ping rounded-full bg-white" />
                Recording {formatTimer(recordingSeconds)}
              </div>
            )}
          </div>

          <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wider text-sky-400">
                Current Question
              </span>
              <button
                type="button"
                onClick={replayLastQuestion}
                disabled={isAiSpeaking || !currentQuestion}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2.5 py-1 text-xs text-slate-300 hover:bg-slate-800 disabled:opacity-40"
              >
                <Volume2 className="h-3.5 w-3.5" />
                Replay Voice
              </button>
            </div>
            <p className="mt-2.5 text-base font-medium leading-relaxed text-white">
              {currentQuestion || 'Preparing your opening question...'}
            </p>
          </div>

          <div className="space-y-3 rounded-2xl border border-slate-800 bg-slate-900/80 p-5">
            {interviewState === 'PROCESSING_TURN' ? (
              <div className="flex items-center justify-center gap-2.5 py-3 text-sm text-amber-300">
                <Loader2 className="h-5 w-5 animate-spin" />
                Running Whisper STT &amp; Ollama Evaluation...
              </div>
            ) : !isRecording ? (
              <button
                type="button"
                onClick={startRecording}
                disabled={!canAnswer || !micAvailable || isAiSpeaking || audioPlayBlocked}
                className="flex w-full items-center justify-center gap-2 rounded-xl bg-emerald-500 px-5 py-3.5 text-sm font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:cursor-not-allowed disabled:opacity-40"
              >
                <Mic className="h-4 w-4" />
                {isPaused
                  ? 'Interview Paused — Click Resume'
                  : audioPlayBlocked
                    ? 'Click Play Question Audio Above First'
                    : isAiSpeaking
                      ? 'Wait for AI to finish speaking...'
                      : canAnswer
                        ? 'Click to Speak Your Answer'
                        : 'Waiting...'}
              </button>
            ) : (
              <button
                type="button"
                onClick={stopAndSubmitRecording}
                className="flex w-full items-center justify-center gap-2 rounded-xl bg-rose-500 px-5 py-3.5 text-sm font-semibold text-white transition hover:bg-rose-400"
              >
                <Square className="h-4 w-4 fill-current" />
                Stop &amp; Submit Answer ({formatTimer(recordingSeconds)})
              </button>
            )}

            <form onSubmit={handleTextSubmit} className="flex gap-2 pt-1">
              <input
                type="text"
                value={textDraft}
                onChange={(e) => setTextDraft(e.target.value)}
                disabled={!canAnswer || isRecording}
                placeholder="Or type an answer fallback..."
                className="flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-sky-500 focus:outline-none disabled:opacity-40"
              />
              <button
                type="submit"
                disabled={!canAnswer || isRecording || !textDraft.trim()}
                className="inline-flex items-center justify-center rounded-xl border border-slate-700 bg-slate-800 px-3.5 text-slate-200 hover:bg-slate-700 disabled:opacity-40"
              >
                <Send className="h-4 w-4" />
              </button>
            </form>
          </div>
        </div>

        {/* Right: Live Transcript & Practice Coaching */}
        <div className="flex h-[600px] flex-col gap-4 lg:col-span-7">
          <div className="flex-1 space-y-3 overflow-y-auto rounded-2xl border border-slate-800 bg-slate-900/80 p-5">
            <div className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Live Conversation Transcript
            </div>

            {messages.length === 0 && (
              <div className="py-12 text-center text-sm text-slate-500">
                Starting session with Ollama &amp; Piper TTS...
              </div>
            )}

            {messages.map((msg) => (
              <div
                key={msg.id}
                className={`flex flex-col ${
                  msg.role === 'user' ? 'items-end' : 'items-start'
                }`}
              >
                <div
                  className={`max-w-[85%] rounded-2xl px-4 py-3 text-sm leading-relaxed ${
                    msg.role === 'user'
                      ? 'bg-sky-500/15 text-sky-50 border border-sky-500/30'
                      : 'bg-slate-800/90 text-slate-100 border border-slate-700'
                  }`}
                >
                  <div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-slate-400">
                    {msg.role === 'user' ? 'You' : 'AI Interviewer'}
                  </div>
                  {msg.text}

                  {msg.role === 'user' && msg.wpm !== undefined && (
                    <div className="mt-2 flex flex-wrap gap-2 text-[11px] text-slate-300">
                      <span className="rounded bg-slate-900/80 px-2 py-0.5">
                        {msg.wpm} WPM
                      </span>
                      <span className="rounded bg-slate-900/80 px-2 py-0.5">
                        Fillers: {msg.totalFillers}
                      </span>
                      {msg.audioMetrics && (
                        <>
                          <span className="rounded bg-slate-900/80 px-2 py-0.5">
                            Pauses: {msg.audioMetrics.pause_count}
                          </span>
                          <span className="rounded bg-slate-900/80 px-2 py-0.5 text-emerald-300">
                            {msg.audioMetrics.clarity_label}
                          </span>
                        </>
                      )}
                    </div>
                  )}
                </div>
              </div>
            ))}
            {isRecording && liveTranscript && (
              <div className="flex flex-col items-end">
                <div className="max-w-[85%] rounded-2xl border border-dashed border-sky-400/40 bg-sky-500/10 px-4 py-2.5 text-sm italic leading-relaxed text-sky-200">
                  <div className="mb-0.5 text-[10px] font-semibold uppercase tracking-wide text-sky-400">
                    You (Live Captions — finalizing with Whisper on submit...)
                  </div>
                  {liveTranscript}
                </div>
              </div>
            )}
            <div ref={chatEndRef} />
          </div>

          {practiceFeedback && sessionConfig?.mode === 'practice' && (
            <div className="rounded-2xl border border-emerald-500/30 bg-emerald-950/20 p-4 text-sm">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-emerald-300">
                  Practice Mode Turn Feedback
                </span>
                <span className="rounded-lg bg-emerald-500/20 px-2.5 py-0.5 font-semibold text-emerald-200">
                  {practiceFeedback.overall_score} / 10
                </span>
              </div>
              {practiceFeedback.incorrect_statements?.length > 0 && (
                <p className="mt-2 text-xs text-rose-300">
                  <strong>To correct:</strong>{' '}
                  {practiceFeedback.incorrect_statements.join('; ')}
                </p>
              )}
              {practiceFeedback.missing_concepts?.length > 0 && (
                <p className="mt-1.5 text-xs text-amber-200">
                  <strong>Missing points:</strong>{' '}
                  {practiceFeedback.missing_concepts.join('; ')}
                </p>
              )}
              {practiceFeedback.ideal_explanation && (
                <p className="mt-1.5 text-xs text-slate-300">
                  <strong>Ideal takeaway:</strong> {practiceFeedback.ideal_explanation}
                </p>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
