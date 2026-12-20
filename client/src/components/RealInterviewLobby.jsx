import { useEffect, useRef, useState } from 'react'
import {
  AlertCircle,
  ArrowLeft,
  Camera,
  CheckCircle2,
  Loader2,
  Mic,
  ShieldCheck,
  Sparkles,
  UserCheck,
  VideoOff,
} from 'lucide-react'
import { aiHttpClient } from '../config/api'

const CHECK_LABELS = [
  { key: 'lightingOk', label: 'Room Lighting Brightness' },
  { key: 'faceDetected', label: 'Face Clearly Visible' },
  { key: 'centeredOk', label: 'Centered Upper-Body Framing' },
  { key: 'distanceOk', label: 'Comfortable Camera Distance' },
  { key: 'postureUpright', label: 'Upright Sitting Posture' },
]

export function RealInterviewLobby({ config, onJoin, onCancel }) {
  const videoRef = useRef(null)
  const streamRef = useRef(null)
  const handedOffRef = useRef(false)
  const inFlightRef = useRef(false)

  const [stream, setStream] = useState(null)
  const [mediaStatus, setMediaStatus] = useState('requesting') // requesting | ready | audio_only | denied
  const [mediaNotice, setMediaNotice] = useState('')
  const [readiness, setReadiness] = useState(null)
  const [checkError, setCheckError] = useState('')

  useEffect(() => {
    let active = true

    const initDevices = async () => {
      if (!navigator.mediaDevices?.getUserMedia) {
        if (active) {
          setMediaStatus('denied')
          setMediaNotice('Browser media devices unavailable. You can still join with text fallback.')
        }
        return
      }

      try {
        const acquired = await navigator.mediaDevices.getUserMedia({
          audio: true,
          video: Boolean(config.enableWebcam),
        })
        if (!active) {
          acquired.getTracks().forEach((t) => t.stop())
          return
        }
        streamRef.current = acquired
        setStream(acquired)
        setMediaStatus(acquired.getVideoTracks().length > 0 ? 'ready' : 'audio_only')
      } catch {
        if (config.enableWebcam) {
          try {
            const audioOnly = await navigator.mediaDevices.getUserMedia({
              audio: true,
              video: false,
            })
            if (!active) {
              audioOnly.getTracks().forEach((t) => t.stop())
              return
            }
            streamRef.current = audioOnly
            setStream(audioOnly)
            setMediaStatus('audio_only')
            setMediaNotice('Webcam unavailable or busy — continuing with microphone only.')
            return
          } catch {
            // Fall through to denied
          }
        }
        if (active) {
          setMediaStatus('denied')
          setMediaNotice('Microphone/webcam permission denied. You can still join and type answers.')
        }
      }
    }

    initDevices()

    return () => {
      active = false
      if (!handedOffRef.current && streamRef.current) {
        streamRef.current.getTracks().forEach((t) => t.stop())
        streamRef.current = null
      }
    }
  }, [config.enableWebcam])

  useEffect(() => {
    if (videoRef.current) {
      videoRef.current.srcObject = stream || null
    }
  }, [stream])

  const hasVideo = Boolean(stream && stream.getVideoTracks().length > 0)

  // Poll OpenCV + MediaPipe readiness check every 1.2 seconds while in the check-in room
  useEffect(() => {
    if (!hasVideo) return undefined

    let active = true
    const canvas = document.createElement('canvas')
    canvas.width = 320
    canvas.height = 240
    const ctx = canvas.getContext('2d')

    const inspectFrame = async () => {
      const video = videoRef.current
      if (!video || !ctx || video.readyState < 2 || inFlightRef.current) return
      inFlightRef.current = true
      try {
        ctx.drawImage(video, 0, 0, canvas.width, canvas.height)
        const dataUrl = canvas.toDataURL('image/jpeg', 0.65)
        const res = await aiHttpClient.post('/ai/check-readiness', {
          image_base64: dataUrl,
        })
        if (active) {
          setReadiness(res.data)
          setCheckError('')
        }
      } catch {
        if (active) {
          setCheckError('Waiting for live camera readiness analyzer on port 8000...')
        }
      } finally {
        inFlightRef.current = false
      }
    }

    const warmTimer = setTimeout(inspectFrame, 450)
    const pollTimer = setInterval(inspectFrame, 1200)

    return () => {
      active = false
      clearTimeout(warmTimer)
      clearInterval(pollTimer)
    }
  }, [hasVideo])

  const handleJoinRoom = () => {
    handedOffRef.current = true
    onJoin(streamRef.current)
  }

  const isCameraReady = !hasVideo || Boolean(readiness?.isReady)
  const checks = readiness?.checks || {}

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-800 bg-slate-900/90 px-6 py-4">
        <div>
          <div className="inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-sky-400">
            <ShieldCheck className="h-4 w-4" />
            Real Interview Check-In Lobby
          </div>
          <h2 className="mt-1 text-xl font-bold text-white">
            {config.jobRole} — Camera, Posture &amp; Setup Check
          </h2>
        </div>
        <button
          type="button"
          onClick={onCancel}
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-800 px-3.5 py-2 text-xs font-medium text-slate-300 hover:bg-slate-700 hover:text-white"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to Setup
        </button>
      </div>

      {mediaNotice && (
        <div className="flex items-center gap-2.5 rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-sm text-amber-200">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{mediaNotice}</span>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left: Live Webcam Check + Posture Frame Overlay */}
        <div className="space-y-4 lg:col-span-7">
          <div className="relative aspect-video overflow-hidden rounded-2xl border border-slate-800 bg-slate-950 shadow-xl">
            {hasVideo ? (
              <>
                <video
                  ref={videoRef}
                  autoPlay
                  muted
                  playsInline
                  className="h-full w-full scale-x-[-1] object-cover"
                />
                {/* Subtle interview framing guide */}
                <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
                  <div
                    className={`h-[72%] w-[44%] rounded-3xl border-2 border-dashed transition ${
                      readiness?.isReady
                        ? 'border-emerald-400/70'
                        : 'border-sky-400/50'
                    }`}
                  />
                </div>
              </>
            ) : (
              <div className="flex h-full flex-col items-center justify-center gap-2 text-slate-400">
                {mediaStatus === 'requesting' ? (
                  <>
                    <Loader2 className="h-7 w-7 animate-spin text-sky-400" />
                    <span className="text-sm">Requesting camera &amp; microphone...</span>
                  </>
                ) : (
                  <>
                    <VideoOff className="h-8 w-8 text-slate-500" />
                    <span className="text-sm">Camera preview disabled or unavailable</span>
                  </>
                )}
              </div>
            )}

            {hasVideo && (
              <div
                className={`absolute top-3 left-3 inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold shadow ${
                  readiness?.isReady
                    ? 'bg-emerald-900/90 text-emerald-200'
                    : 'bg-slate-900/90 text-amber-200'
                }`}
              >
                <Camera className="h-3.5 w-3.5" />
                {readiness
                  ? readiness.isReady
                    ? 'Posture & Lighting Ready'
                    : 'Adjust Camera / Posture'
                  : 'Analyzing Frame...'}
              </div>
            )}
          </div>

          {/* Live Checklist from OpenCV + MediaPipe */}
          {hasVideo && (
            <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold text-white">
                  Live Appearance &amp; Framing Check
                </h3>
                {readiness?.metrics && (
                  <span className="text-[11px] text-slate-400">
                    Brightness: {readiness.metrics.brightness} | Head Tilt:{' '}
                    {readiness.metrics.rollDeg ?? 0}°
                  </span>
                )}
              </div>

              {checkError ? (
                <p className="mt-2 text-xs text-amber-300">{checkError}</p>
              ) : (
                <div className="mt-3 grid gap-2 sm:grid-cols-2">
                  {CHECK_LABELS.map(({ key, label }) => {
                    const passed = Boolean(checks[key])
                    return (
                      <div
                        key={key}
                        className={`flex items-center gap-2 rounded-xl border px-3 py-2 text-xs ${
                          readiness
                            ? passed
                              ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-200'
                              : 'border-amber-500/30 bg-amber-500/10 text-amber-200'
                            : 'border-slate-800 bg-slate-950/60 text-slate-400'
                        }`}
                      >
                        <CheckCircle2
                          className={`h-3.5 w-3.5 shrink-0 ${
                            readiness
                              ? passed
                                ? 'text-emerald-400'
                                : 'text-amber-400'
                              : 'text-slate-600'
                          }`}
                        />
                        <span>{label}</span>
                      </div>
                    )
                  })}
                </div>
              )}

              {readiness?.tips?.length > 0 && (
                <ul className="mt-3 list-disc space-y-1 pl-5 text-xs text-amber-200">
                  {readiness.tips.map((tip, idx) => (
                    <li key={idx}>{tip}</li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>

        {/* Right: Panel Format Brief & Join Button */}
        <div className="flex flex-col justify-between rounded-2xl border border-slate-800 bg-slate-900/80 p-6 lg:col-span-5">
          <div className="space-y-4">
            <div className="inline-flex items-center gap-2 rounded-full border border-sky-500/30 bg-sky-500/10 px-3 py-1 text-xs font-medium text-sky-300">
              <UserCheck className="h-3.5 w-3.5" />
              Panelist: Alex (Senior Interviewer)
            </div>

            <h3 className="text-lg font-bold text-white">What to Expect Inside</h3>
            <ul className="space-y-2.5 text-sm text-slate-300">
              <li className="flex items-start gap-2">
                <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-sky-400" />
                <span>
                  <strong>Structured Rounds ({config.maxQuestions} core topics):</strong> Starts
                  with your resume projects, rotates across technical skills, and closes with an HR
                  behavioral round.
                </span>
              </li>
              <li className="flex items-start gap-2">
                <Mic className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
                <span>
                  <strong>Hands-Free Conversation:</strong> Just speak naturally when your mic opens
                  — pausing for ~2.2 seconds automatically submits your answer (or click Done
                  anytime).
                </span>
              </li>
              <li className="flex items-start gap-2">
                <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-violet-400" />
                <span>
                  <strong>Final Hiring Decision &amp; Style Critique:</strong> No mid-round spoilers;
                  after completion you receive a Hire/Not Hired verdict, talking-style feedback, and
                  question-by-question review.
                </span>
              </li>
            </ul>
          </div>

          <div className="mt-6 space-y-2.5 border-t border-slate-800 pt-5">
            <button
              type="button"
              disabled={mediaStatus === 'requesting'}
              onClick={handleJoinRoom}
              className={`flex w-full items-center justify-center gap-2 rounded-xl px-5 py-3.5 text-sm font-semibold transition ${
                isCameraReady
                  ? 'bg-emerald-500 text-slate-950 shadow-lg shadow-emerald-500/20 hover:bg-emerald-400'
                  : 'bg-sky-500 text-slate-950 hover:bg-sky-400'
              } disabled:opacity-50`}
            >
              <ShieldCheck className="h-4 w-4" />
              {mediaStatus === 'requesting'
                ? 'Preparing Camera & Mic...'
                : isCameraReady
                  ? 'Join Interview Room'
                  : 'Join Interview Room Anyway'}
            </button>
            <p className="text-center text-[11px] text-slate-500">
              {hasVideo
                ? isCameraReady
                  ? 'Everything looks great — click to enter your 1-on-1 call.'
                  : 'For best eye-contact and posture scores, follow the lighting/framing tips above first.'
                : 'Entering in voice/text mode.'}
            </p>
          </div>
        </div>
      </div>
    </div>
  )
}
