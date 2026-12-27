import { useEffect, useRef, useState } from 'react'
import {
  Activity,
  AlertCircle,
  Bot,
  CheckCircle2,
  Clock,
  Eye,
  Loader2,
  MessageSquare,
  Mic,
  MicOff,
  Pause,
  PhoneOff,
  Play,
  Send,
  Sparkles,
  Square,
  User,
  VideoOff,
  Volume2,
} from 'lucide-react'
import { useWebcamSampler } from '../hooks/useWebcamSampler'

const STATE_BADGES = {
  IDLE: { label: 'Joining Room...', color: 'bg-slate-800 text-slate-200 border-slate-700' },
  AI_ASKING: {
    label: 'Interviewer Speaking',
    color: 'bg-violet-500/20 text-violet-300 border-violet-500/40',
  },
  WAITING_FOR_USER: {
    label: 'Your Turn — Speak Naturally',
    color: 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40',
  },
  USER_SPEAKING: {
    label: 'Listening to Your Answer...',
    color: 'bg-rose-500/20 text-rose-300 border-rose-500/40',
  },
  PROCESSING_TURN: {
    label: 'Evaluating Response...',
    color: 'bg-amber-500/20 text-amber-300 border-amber-500/40',
  },
  PAUSED: {
    label: 'Interview Paused',
    color: 'bg-amber-500/15 text-amber-200 border-amber-500/40',
  },
  COMPLETED: {
    label: 'Generating Final Report...',
    color: 'bg-sky-500/20 text-sky-300 border-sky-500/40',
  },
}

function formatTimer(seconds) {
  const mins = String(Math.floor(seconds / 60)).padStart(2, '0')
  const secs = String(seconds % 60).padStart(2, '0')
  return `${mins}:${secs}`
}

export function RealInterviewStudio({ interview }) {
  const videoRef = useRef(null)
  const chatEndRef = useRef(null)
  const [textDraft, setTextDraft] = useState('')
  const [showTranscript, setShowTranscript] = useState(true)

  const {
    connectionStatus,
    ollamaOnline,
    interviewState,
    sessionConfig,
    currentQuestion,
    difficulty,
    isFollowUp,
    messages,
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
    handsFreeEnabled,
    setHandsFreeEnabled,
    isMicMuted,
    toggleMicMute,
    liveVolume,
    silenceProgress,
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
    if (showTranscript) {
      chatEndRef.current?.scrollIntoView({ behavior: 'smooth' })
    }
  }, [messages, showTranscript, liveTranscript])

  const hasVideo = Boolean(mediaStream && mediaStream.getVideoTracks().length > 0)

  useWebcamSampler({ videoRef, hasVideo, interviewState, sendVideoFrame })

  const badge = STATE_BADGES[interviewState] || STATE_BADGES.IDLE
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
      {/* Top Interview Call Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-800 bg-slate-900/90 px-5 py-3.5">
        <div className="flex flex-wrap items-center gap-2.5">
          <span
            className={`h-2.5 w-2.5 rounded-full ${
              isPaused ? 'bg-amber-400' : 'bg-rose-500 animate-pulse'
            }`}
          />
          <span className="text-sm font-semibold text-white">
            {sessionConfig?.jobRole}
          </span>
          <span className="rounded-full border border-sky-500/40 bg-sky-500/15 px-2.5 py-0.5 text-xs font-medium text-sky-300">
            Real Interview Mode
          </span>
          <span className="rounded-full border border-slate-700 bg-slate-800 px-2.5 py-0.5 text-xs capitalize text-slate-300">
            Q {questionMeta?.current ?? 1}/{questionMeta?.total ?? sessionConfig?.maxQuestions} • {difficulty}
          </span>
          {isFollowUp && (
            <span className="rounded-full border border-amber-500/40 bg-amber-500/15 px-2.5 py-0.5 text-xs text-amber-300">
              Follow-Up Probe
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
              className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-semibold ${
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
            className="inline-flex items-center gap-1.5 rounded-xl border border-rose-500/40 bg-rose-500/15 px-3.5 py-1.5 text-xs font-semibold text-rose-200 hover:bg-rose-500/25"
          >
            <PhoneOff className="h-3.5 w-3.5" />
            End &amp; Generate Report
          </button>
        </div>
      </div>

      {audioPlayBlocked && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-violet-500/40 bg-violet-500/15 px-4 py-3 text-sm text-violet-100">
          <span>Browser paused autoplay audio. Click to hear Alex&apos;s question before replying:</span>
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

      {/* 2-Tile Video Call Stage (Interviewer + Candidate) */}
      <div className="grid gap-5 md:grid-cols-2">
        {/* Tile 1: Human-Like AI Interviewer */}
        <div className="relative flex aspect-video flex-col items-center justify-center overflow-hidden rounded-2xl border border-slate-800 bg-gradient-to-br from-slate-900 via-slate-950 to-sky-950/60 p-6 shadow-xl">
          <div className="absolute top-3 left-3 inline-flex items-center gap-1.5 rounded-full bg-slate-900/85 px-3 py-1 text-xs font-medium text-slate-200">
            <Bot className="h-3.5 w-3.5 text-sky-400" />
            Alex • Senior Interviewer
          </div>

          {interviewState === 'PROCESSING_TURN' && (
            <div className="absolute top-3 right-3 inline-flex items-center gap-1.5 rounded-full bg-amber-900/85 px-2.5 py-1 text-[11px] font-medium text-amber-200">
              <Loader2 className="h-3 w-3 animate-spin" />
              Taking Notes...
            </div>
          )}

          <div className="relative flex items-center justify-center">
            {isAiSpeaking && (
              <>
                <span className="absolute h-32 w-32 animate-ping rounded-full bg-violet-500/20" />
                <span className="absolute h-28 w-28 animate-pulse rounded-full border-2 border-violet-400/50" />
              </>
            )}
            <div
              className={`flex h-24 w-24 items-center justify-center rounded-full border-2 transition ${
                isAiSpeaking
                  ? 'border-violet-400 bg-violet-500/20 shadow-lg shadow-violet-500/30'
                  : 'border-slate-700 bg-slate-800/80'
              }`}
            >
              <Bot
                className={`h-11 w-11 ${
                  isAiSpeaking ? 'text-violet-300' : 'text-sky-300'
                }`}
              />
            </div>
          </div>

          <div className="mt-4 text-center">
            <div className="text-sm font-semibold text-white">
              {isAiSpeaking
                ? 'Speaking question aloud...'
                : interviewState === 'PROCESSING_TURN'
                  ? 'Reviewing your explanation...'
                  : canAnswer
                    ? 'Listening attentively'
                    : 'Connecting audio...'}
            </div>
            {isAiSpeaking && (
              <div className="mt-2 flex items-center justify-center gap-1">
                <span className="h-3 w-1 animate-bounce rounded-full bg-violet-400" />
                <span className="h-5 w-1 animate-bounce rounded-full bg-sky-400 [animation-delay:120ms]" />
                <span className="h-4 w-1 animate-bounce rounded-full bg-violet-400 [animation-delay:240ms]" />
                <span className="h-2.5 w-1 animate-bounce rounded-full bg-sky-400 [animation-delay:360ms]" />
              </div>
            )}
          </div>
        </div>

        {/* Tile 2: Candidate Live Camera & Voice Telemetry */}
        <div className="relative aspect-video overflow-hidden rounded-2xl border border-slate-800 bg-slate-950 shadow-xl">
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
              <div className="flex h-16 w-16 items-center justify-center rounded-full border border-slate-800 bg-slate-900">
                <User className="h-8 w-8 text-slate-400" />
              </div>
              <span className="inline-flex items-center gap-1 text-xs">
                <VideoOff className="h-3.5 w-3.5" /> Camera Off (Voice Mode)
              </span>
            </div>
          )}

          <div className="absolute top-3 left-3 inline-flex items-center gap-1.5 rounded-full bg-slate-900/85 px-3 py-1 text-xs font-medium text-white">
            <User className="h-3.5 w-3.5 text-emerald-400" />
            You (Candidate)
          </div>

          {hasVideo && visionStatus && (
            <div className="absolute top-3 right-3 flex flex-col items-end gap-1.5">
              <div
                className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-medium shadow ${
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
                    ? 'Eye Contact Good'
                    : 'Look Toward Camera'}
              </div>
              {visionStatus.faceDetected && (
                <div
                  className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-medium shadow ${
                    visionStatus.postureUpright
                      ? 'bg-emerald-900/90 text-emerald-200'
                      : 'bg-amber-900/90 text-amber-200'
                  }`}
                >
                  <CheckCircle2 className="h-3 w-3" />
                  {visionStatus.postureUpright ? 'Posture Upright' : 'Sit Upright'}
                </div>
              )}
            </div>
          )}

          {/* Bottom live mic status & hands-free silence bar */}
          <div className="absolute inset-x-3 bottom-3 flex items-center justify-between gap-3">
            {isMicMuted ? (
              <div className="inline-flex items-center gap-1.5 rounded-full bg-rose-900/90 px-3 py-1 text-xs font-medium text-rose-100">
                <MicOff className="h-3.5 w-3.5" />
                Microphone Muted
              </div>
            ) : isRecording ? (
              <div className="inline-flex items-center gap-2 rounded-full bg-rose-600/90 px-3 py-1 text-xs font-medium text-white shadow">
                <span className="h-2 w-2 animate-ping rounded-full bg-white" />
                Listening {formatTimer(recordingSeconds)}
              </div>
            ) : (
              <div className="inline-flex items-center gap-1.5 rounded-full bg-slate-900/80 px-3 py-1 text-xs text-slate-300">
                <Mic className="h-3.5 w-3.5 text-slate-400" />
                {isAiSpeaking ? 'Mic paused while AI speaks' : 'Ready'}
              </div>
            )}

            {isRecording && !isMicMuted && (
              <div className="flex items-center gap-2 rounded-full bg-slate-950/85 px-3 py-1.5">
                <div className="h-1.5 w-16 overflow-hidden rounded-full bg-slate-800">
                  <div
                    className="h-full rounded-full bg-emerald-400 transition-all duration-75"
                    style={{ width: `${liveVolume}%` }}
                  />
                </div>
                {silenceProgress > 15 && (
                  <span className="text-[10px] font-medium text-amber-300">
                    Sending {silenceProgress}%
                  </span>
                )}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Active Question Prompt Card + Call Controls */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/85 p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1.5 flex-1 min-w-[240px]">
            <div className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-sky-400">
              <Sparkles className="h-3.5 w-3.5" />
              Current Interview Question
            </div>
            <p className="text-base font-medium leading-relaxed text-white sm:text-lg">
              {currentQuestion || 'Alex is joining and preparing your opening question...'}
            </p>
          </div>

          <button
            type="button"
            onClick={replayLastQuestion}
            disabled={isAiSpeaking || !currentQuestion}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-800 px-3 py-2 text-xs font-medium text-slate-200 hover:bg-slate-700 disabled:opacity-40"
          >
            <Volume2 className="h-3.5 w-3.5" />
            Replay Audio
          </button>
        </div>

        {/* Hands-Free Call Control Bar */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-800 pt-4">
          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              onClick={toggleMicMute}
              disabled={!micAvailable}
              className={`inline-flex items-center gap-1.5 rounded-xl border px-3.5 py-2.5 text-xs font-semibold transition ${
                isMicMuted
                  ? 'border-rose-500/50 bg-rose-500/20 text-rose-200'
                  : 'border-slate-700 bg-slate-800 text-slate-200 hover:bg-slate-700'
              } disabled:opacity-40`}
            >
              {isMicMuted ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4 text-emerald-400" />}
              {isMicMuted ? 'Unmute Mic' : 'Mute Mic'}
            </button>

            <button
              type="button"
              onClick={() => setHandsFreeEnabled((prev) => !prev)}
              className={`inline-flex items-center gap-1.5 rounded-xl border px-3.5 py-2.5 text-xs font-medium transition ${
                handsFreeEnabled
                  ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-200'
                  : 'border-slate-700 bg-slate-800 text-slate-400'
              }`}
            >
              Hands-Free Auto-Send: {handsFreeEnabled ? 'ON' : 'OFF'}
            </button>

            <button
              type="button"
              onClick={() => setShowTranscript((prev) => !prev)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-800 px-3.5 py-2.5 text-xs font-medium text-slate-300 hover:bg-slate-700"
            >
              <MessageSquare className="h-4 w-4" />
              {showTranscript ? 'Hide Transcript' : 'Show Transcript'}
            </button>
          </div>

          <div className="flex items-center gap-2.5">
            {interviewState === 'PROCESSING_TURN' ? (
              <div className="inline-flex items-center gap-2 rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-2.5 text-xs font-semibold text-amber-200">
                <Loader2 className="h-4 w-4 animate-spin" />
                Transcribing &amp; Evaluating...
              </div>
            ) : isRecording ? (
              <button
                type="button"
                onClick={stopAndSubmitRecording}
                className="inline-flex items-center gap-2 rounded-xl bg-rose-500 px-5 py-2.5 text-sm font-semibold text-white hover:bg-rose-400"
              >
                <Square className="h-4 w-4 fill-current" />
                Done &amp; Submit Answer ({formatTimer(recordingSeconds)})
              </button>
            ) : (
              <button
                type="button"
                onClick={startRecording}
                disabled={!canAnswer || !micAvailable || isAiSpeaking || isMicMuted || audioPlayBlocked}
                className="inline-flex items-center gap-2 rounded-xl bg-emerald-500 px-5 py-2.5 text-sm font-semibold text-slate-950 hover:bg-emerald-400 disabled:cursor-not-allowed disabled:opacity-40"
              >
                <Mic className="h-4 w-4" />
                {isPaused
                  ? 'Interview Paused — Click Resume'
                  : audioPlayBlocked
                    ? 'Click Play Question Audio Above First'
                    : isAiSpeaking
                      ? 'Wait for Alex to finish...'
                      : isMicMuted
                        ? 'Unmute to Speak'
                        : canAnswer
                          ? handsFreeEnabled
                            ? 'Listening Automatically...'
                            : 'Click to Speak'
                          : 'Preparing Room...'}
              </button>
            )}
          </div>
        </div>

        {/* Typed Answer Fallback */}
        <form onSubmit={handleTextSubmit} className="flex gap-2">
          <input
            type="text"
            value={textDraft}
            onChange={(e) => setTextDraft(e.target.value)}
            disabled={!canAnswer || isRecording}
            placeholder="Need to type instead? Type an answer here while paused/muted..."
            className="flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-sm text-white placeholder-slate-500 focus:border-sky-500 focus:outline-none disabled:opacity-40"
          />
          <button
            type="submit"
            disabled={!canAnswer || isRecording || !textDraft.trim()}
            className="inline-flex items-center justify-center rounded-xl border border-slate-700 bg-slate-800 px-4 text-slate-200 hover:bg-slate-700 disabled:opacity-40"
          >
            <Send className="h-4 w-4" />
          </button>
        </form>
      </div>

      {/* Collapsible Live Conversation Log */}
      {showTranscript && (
        <div className="max-h-72 space-y-3 overflow-y-auto rounded-2xl border border-slate-800 bg-slate-900/75 p-5">
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Live Interview Log (Feedback Saved Until Final Verdict)
          </div>

          {messages.length === 0 && (
            <div className="py-6 text-center text-sm text-slate-500">
              Connecting with Alex via Piper TTS &amp; Ollama...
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
                className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed ${
                  msg.role === 'user'
                    ? 'border border-sky-500/30 bg-sky-500/15 text-sky-50'
                    : 'border border-slate-700 bg-slate-800/90 text-slate-100'
                }`}
              >
                <div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-slate-400">
                  {msg.role === 'user' ? 'You' : 'Alex (Interviewer)'}
                </div>
                {msg.text}
                {msg.role === 'user' && msg.wpm !== undefined && (
                  <div className="mt-2 flex flex-wrap gap-2 text-[11px] text-slate-300">
                    <span className="rounded bg-slate-900/80 px-2 py-0.5">{msg.wpm} WPM</span>
                    <span className="rounded bg-slate-900/80 px-2 py-0.5">
                      Fillers: {msg.totalFillers}
                    </span>
                    {msg.audioMetrics && (
                      <span className="rounded bg-slate-900/80 px-2 py-0.5 text-emerald-300">
                        {msg.audioMetrics.clarity_label}
                      </span>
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
      )}
    </div>
  )
}
