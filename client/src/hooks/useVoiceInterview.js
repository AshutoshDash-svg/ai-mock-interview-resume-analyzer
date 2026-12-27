import { useCallback, useEffect, useRef, useState } from 'react'
import { AI_WS_URL, aiHttpClient, apiClient } from '../config/api'

function pickSupportedAudioMimeType() {
  if (typeof MediaRecorder === 'undefined') {
    return ''
  }
  const candidates = [
    'audio/webm;codecs=opus',
    'audio/webm',
    'audio/ogg;codecs=opus',
  ]
  return candidates.find((type) => MediaRecorder.isTypeSupported(type)) || ''
}

function base64ToWavBlob(audioBase64) {
  const binary = atob(audioBase64)
  const bytes = new Uint8Array(binary.length)
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i)
  }
  return new Blob([bytes], { type: 'audio/wav' })
}

export function useVoiceInterview(user = null) {
  const [connectionStatus, setConnectionStatus] = useState('disconnected')
  const [interviewState, setInterviewState] = useState('IDLE')
  const [lobbyConfig, setLobbyConfig] = useState(null)
  const [sessionConfig, setSessionConfig] = useState(null)
  const [currentQuestion, setCurrentQuestion] = useState('')
  const [difficulty, setDifficulty] = useState('medium')
  const [isFollowUp, setIsFollowUp] = useState(false)
  const [messages, setMessages] = useState([])
  const [practiceFeedback, setPracticeFeedback] = useState(null)
  const [finalReport, setFinalReport] = useState(null)
  const [saveStatus, setSaveStatus] = useState('guest')
  const [errorMessage, setErrorMessage] = useState('')
  const [noticeMessage, setNoticeMessage] = useState('')
  const [isAiSpeaking, setIsAiSpeaking] = useState(false)
  const [isRecording, setIsRecording] = useState(false)
  const [recordingSeconds, setRecordingSeconds] = useState(0)
  const [mediaStream, setMediaStream] = useState(null)
  const [micAvailable, setMicAvailable] = useState(false)
  const [visionStatus, setVisionStatus] = useState(null)
  const [handsFreeEnabled, setHandsFreeEnabled] = useState(true)
  const [isMicMuted, setIsMicMuted] = useState(false)
  const [liveVolume, setLiveVolume] = useState(0)
  const [silenceProgress, setSilenceProgress] = useState(0)
  const [audioPlayBlocked, setAudioPlayBlocked] = useState(false)
  const [elapsedSeconds, setElapsedSeconds] = useState(0)
  const [questionMeta, setQuestionMeta] = useState({ current: 1, total: 3, remaining: 2 })
  const [liveTranscript, setLiveTranscript] = useState('')
  const [ollamaOnline, setOllamaOnline] = useState(true)

  const wsRef = useRef(null)
  const mediaStreamRef = useRef(null)
  const mediaRecorderRef = useRef(null)
  const audioChunksRef = useRef([])
  const audioPlayerRef = useRef(null)
  const lastAiAudioRef = useRef('')
  const pendingNotifyRef = useRef(false)
  const speechRecRef = useRef(null)
  const timerRef = useRef(null)
  const messagesRef = useRef([])
  const sessionConfigRef = useRef(null)
  const lobbyConfigRef = useRef(null)
  const userRef = useRef(user)

  useEffect(() => {
    userRef.current = user
  }, [user])

  const appendMessage = useCallback((entry) => {
    setMessages((prev) => {
      const next = [...prev, entry]
      messagesRef.current = next
      return next
    })
  }, [])

  const stopTimer = useCallback(() => {
    if (timerRef.current) {
      clearInterval(timerRef.current)
      timerRef.current = null
    }
  }, [])

  const stopLiveCaptions = useCallback(() => {
    if (speechRecRef.current) {
      try {
        speechRecRef.current.onresult = null
        speechRecRef.current.onerror = null
        speechRecRef.current.onend = null
        speechRecRef.current.stop()
      } catch {
        // Ignore already-stopped SpeechRecognition instance
      }
      speechRecRef.current = null
    }
    setLiveTranscript('')
  }, [])

  const startLiveCaptions = useCallback(() => {
    stopLiveCaptions()
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition
    if (!SpeechRec) return
    try {
      const rec = new SpeechRec()
      rec.continuous = true
      rec.interimResults = true
      rec.lang = 'en-US'
      rec.onresult = (evt) => {
        let combined = ''
        for (let i = 0; i < evt.results.length; i += 1) {
          combined += evt.results[i][0]?.transcript || ''
        }
        setLiveTranscript(combined.trim())
      }
      rec.onerror = () => {}
      rec.onend = () => {}
      rec.start()
      speechRecRef.current = rec
    } catch {
      speechRecRef.current = null
    }
  }, [stopLiveCaptions])

  const stopAudioPlayback = useCallback(() => {
    if (audioPlayerRef.current) {
      audioPlayerRef.current.onended = null
      audioPlayerRef.current.onerror = null
      audioPlayerRef.current.pause()
      audioPlayerRef.current.src = ''
      audioPlayerRef.current = null
    }
    setIsAiSpeaking(false)
    setAudioPlayBlocked(false)
  }, [])

  const cleanupMediaAndSocket = useCallback(() => {
    stopTimer()
    stopLiveCaptions()
    stopAudioPlayback()
    pendingNotifyRef.current = false

    if (
      mediaRecorderRef.current &&
      mediaRecorderRef.current.state !== 'inactive'
    ) {
      mediaRecorderRef.current.onstop = null
      mediaRecorderRef.current.stop()
    }
    mediaRecorderRef.current = null
    setIsRecording(false)
    setRecordingSeconds(0)

    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach((track) => track.stop())
      mediaStreamRef.current = null
    }
    setMediaStream(null)
    setMicAvailable(false)
    setIsMicMuted(false)
    setLiveVolume(0)
    setSilenceProgress(0)

    if (wsRef.current) {
      wsRef.current.onopen = null
      wsRef.current.onmessage = null
      wsRef.current.onerror = null
      wsRef.current.onclose = null
      if (
        wsRef.current.readyState === WebSocket.OPEN ||
        wsRef.current.readyState === WebSocket.CONNECTING
      ) {
        wsRef.current.close()
      }
      wsRef.current = null
    }
  }, [stopAudioPlayback, stopLiveCaptions, stopTimer])

  useEffect(() => {
    return () => {
      cleanupMediaAndSocket()
    }
  }, [cleanupMediaAndSocket])

  const sendJson = useCallback((payload) => {
    const ws = wsRef.current
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      return false
    }
    ws.send(JSON.stringify(payload))
    return true
  }, [])

  const playAiAudio = useCallback(
    (audioBase64, notifyFinished) => {
      stopAudioPlayback()
      if (!audioBase64) {
        pendingNotifyRef.current = false
        if (notifyFinished) {
          sendJson({ type: 'tts_playback_finished' })
        }
        return
      }

      lastAiAudioRef.current = audioBase64
      pendingNotifyRef.current = Boolean(notifyFinished)
      const blob = base64ToWavBlob(audioBase64)
      const objectUrl = URL.createObjectURL(blob)
      const audio = new Audio(objectUrl)
      audioPlayerRef.current = audio
      setIsAiSpeaking(true)

      const finish = () => {
        URL.revokeObjectURL(objectUrl)
        if (audioPlayerRef.current === audio) {
          audioPlayerRef.current = null
        }
        setIsAiSpeaking(false)
        setAudioPlayBlocked(false)
        const shouldNotify = pendingNotifyRef.current
        pendingNotifyRef.current = false
        if (shouldNotify) {
          sendJson({ type: 'tts_playback_finished' })
        }
      }

      audio.onended = finish
      audio.onerror = finish
      audio.play().catch(() => {
        // Autoplay blocked by browser policy: do NOT unlock mic until user hears/skips audio
        URL.revokeObjectURL(objectUrl)
        if (audioPlayerRef.current === audio) {
          audioPlayerRef.current = null
        }
        setIsAiSpeaking(false)
        setAudioPlayBlocked(true)
      })
    },
    [sendJson, stopAudioPlayback],
  )

  const playPendingAiAudio = useCallback(() => {
    if (!lastAiAudioRef.current) return
    playAiAudio(lastAiAudioRef.current, pendingNotifyRef.current)
  }, [playAiAudio])

  const skipAudioPlayback = useCallback(() => {
    stopAudioPlayback()
    const shouldNotify = pendingNotifyRef.current
    pendingNotifyRef.current = false
    if (shouldNotify) {
      sendJson({ type: 'tts_playback_finished' })
    }
  }, [sendJson, stopAudioPlayback])

  const replayLastQuestion = useCallback(() => {
    if (!lastAiAudioRef.current) return
    playAiAudio(lastAiAudioRef.current, pendingNotifyRef.current)
  }, [playAiAudio])

  const persistFinalReport = useCallback(async (report) => {
    if (!userRef.current) {
      setSaveStatus('guest')
      return
    }
    setSaveStatus('saving')
    try {
      await apiClient.post('/api/interviews', {
        report,
        resumeId: sessionConfigRef.current?.resumeId || null,
        transcript: messagesRef.current.map((m) => ({
          role: m.role,
          text: m.text,
          difficulty: m.difficulty || '',
          isFollowUp: Boolean(m.isFollowUp),
          wpm: m.wpm,
          totalFillers: m.totalFillers,
        })),
      })
      setSaveStatus('saved')
    } catch {
      setSaveStatus('error')
    }
  }, [])

  const startInterview = useCallback(
    async (config, preAcquiredStream = null) => {
      cleanupMediaAndSocket()
      setLobbyConfig(null)
      lobbyConfigRef.current = null
      setErrorMessage('')
      setNoticeMessage('')
      setMessages([])
      messagesRef.current = []
      setPracticeFeedback(null)
      setFinalReport(null)
      setSaveStatus(userRef.current ? 'saving' : 'guest')
      setCurrentQuestion('')
      setDifficulty(config.difficulty)
      setIsFollowUp(false)
      setElapsedSeconds(0)
      setQuestionMeta({
        current: 1,
        total: Number(config.maxQuestions || 3),
        remaining: Math.max(0, Number(config.maxQuestions || 3) - 1),
      })
      setHandsFreeEnabled(config.mode === 'real')
      setSessionConfig(config)
      sessionConfigRef.current = config
      setInterviewState('IDLE')
      setConnectionStatus('connecting')

      if (preAcquiredStream) {
        mediaStreamRef.current = preAcquiredStream
        setMediaStream(preAcquiredStream)
        setMicAvailable(preAcquiredStream.getAudioTracks().length > 0)
        if (config.enableWebcam && preAcquiredStream.getVideoTracks().length === 0) {
          setNoticeMessage('Camera unavailable, continuing with microphone only.')
        } else if (preAcquiredStream.getAudioTracks().length === 0) {
          setNoticeMessage('Microphone unavailable. You can still type answers below.')
        }
      } else if (navigator.mediaDevices?.getUserMedia) {
        let stream = null
        try {
          stream = await navigator.mediaDevices.getUserMedia({
            audio: true,
            video: Boolean(config.enableWebcam),
          })
        } catch {
          if (config.enableWebcam) {
            try {
              // If camera is busy or blocked, keep the microphone working
              stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false })
              setNoticeMessage('Camera unavailable, continuing with microphone only.')
            } catch {
              stream = null
            }
          }
        }

        if (stream) {
          mediaStreamRef.current = stream
          setMediaStream(stream)
          setMicAvailable(stream.getAudioTracks().length > 0)
        } else {
          setMicAvailable(false)
          setNoticeMessage(
            (prev) =>
              prev ||
              'Microphone permission was blocked. You can still type answers below.',
          )
        }
      }

      const sessionId =
        typeof crypto !== 'undefined' && crypto.randomUUID
          ? crypto.randomUUID()
          : `session-${Date.now()}`

      const ws = new WebSocket(`${AI_WS_URL}/ws/interview/${sessionId}`)
      wsRef.current = ws

      ws.onopen = () => {
        setConnectionStatus('connected')
        ws.send(
          JSON.stringify({
            type: 'start_session',
            mode: config.mode,
            job_role: config.jobRole,
            difficulty: config.difficulty,
            max_questions: Number(config.maxQuestions),
            max_follow_ups: 2,
            resume_summary: config.resumeSummary,
          }),
        )
      }

      ws.onmessage = (event) => {
        let data
        try {
          data = JSON.parse(event.data)
        } catch {
          return
        }

        if (data.type === 'state_change') {
          setInterviewState(data.state)
          if (data.elapsed_seconds !== undefined) {
            setElapsedSeconds(Number(data.elapsed_seconds))
          }
          if (data.core_question_number !== undefined) {
            setQuestionMeta({
              current: Number(data.core_question_number),
              total: Number(data.max_core_questions || sessionConfigRef.current?.maxQuestions || 3),
              remaining: Number(data.remaining_questions ?? 0),
            })
          }
          return
        }

        if (data.type === 'transcript') {
          setNoticeMessage('')
          appendMessage({
            id: `user-${Date.now()}-${messagesRef.current.length}`,
            role: 'user',
            text: data.text,
            wpm: data.estimated_wpm,
            fillers: data.filler_word_counts,
            totalFillers: data.total_filler_words,
            audioMetrics: data.audio_metrics || null,
          })
          return
        }

        if (data.type === 'vision_status') {
          setVisionStatus({
            faceDetected: Boolean(data.face_detected),
            lookingAtScreen: Boolean(data.looking_at_screen),
            postureUpright: Boolean(data.posture_upright),
            yawDeg: data.yaw_deg,
            pitchDeg: data.pitch_deg,
          })
          return
        }

        if (data.type === 'turn_feedback') {
          setPracticeFeedback(data.evaluation)
          return
        }

        if (data.type === 'ai_turn') {
          setDifficulty(data.difficulty || 'medium')
          setIsFollowUp(Boolean(data.is_follow_up))
          if (data.next_question) {
            setCurrentQuestion(data.next_question)
          }
          appendMessage({
            id: `ai-${Date.now()}-${messagesRef.current.length}`,
            role: 'ai',
            text: data.text,
            difficulty: data.difficulty,
            isFollowUp: Boolean(data.is_follow_up),
          })
          playAiAudio(data.audio_base64, !data.is_completed)
          return
        }

        if (data.type === 'final_report') {
          setFinalReport(data.report)
          setInterviewState('COMPLETED')
          persistFinalReport(data.report)
          return
        }

        if (data.type === 'no_speech_detected') {
          setNoticeMessage(data.message)
          return
        }

        if (data.type === 'error') {
          setErrorMessage(data.message)
        }
      }

      ws.onerror = () => {
        setConnectionStatus('error')
        setErrorMessage(
          'Could not connect to AI Voice Server (ws://127.0.0.1:8000). Make sure Uvicorn is running.',
        )
      }

      ws.onclose = () => {
        setConnectionStatus((prev) => (prev === 'error' ? 'error' : 'disconnected'))
      }
    },
    [appendMessage, cleanupMediaAndSocket, persistFinalReport, playAiAudio],
  )

  const startRecording = useCallback(() => {
    setErrorMessage('')
    setNoticeMessage('')
    const stream = mediaStreamRef.current
    if (!stream || stream.getAudioTracks().length === 0) {
      setErrorMessage('No microphone stream active. Use text reply below.')
      return
    }

    const audioOnlyStream = new MediaStream(stream.getAudioTracks())
    const mimeType = pickSupportedAudioMimeType()
    const recorder = mimeType
      ? new MediaRecorder(audioOnlyStream, { mimeType })
      : new MediaRecorder(audioOnlyStream)

    audioChunksRef.current = []
    recorder.ondataavailable = (ev) => {
      if (ev.data && ev.data.size > 0) {
        audioChunksRef.current.push(ev.data)
      }
    }

    sendJson({ type: 'user_started_speaking' })
    recorder.start(250)
    mediaRecorderRef.current = recorder
    setIsRecording(true)
    setRecordingSeconds(0)
    startLiveCaptions()

    stopTimer()
    timerRef.current = setInterval(() => {
      setRecordingSeconds((sec) => sec + 1)
    }, 1000)
  }, [sendJson, startLiveCaptions, stopTimer])

  const stopAndSubmitRecording = useCallback(() => {
    const recorder = mediaRecorderRef.current
    if (!recorder || recorder.state === 'inactive') {
      return
    }

    stopTimer()
    stopLiveCaptions()
    setIsRecording(false)
    setSilenceProgress(0)
    setLiveVolume(0)

    recorder.onstop = async () => {
      mediaRecorderRef.current = null
      const mimeType = recorder.mimeType || 'audio/webm'
      const audioBlob = new Blob(audioChunksRef.current, { type: mimeType })
      audioChunksRef.current = []

      if (audioBlob.size === 0) {
        setNoticeMessage('No audio captured. Please try speaking again.')
        return
      }

      const ws = wsRef.current
      if (!ws || ws.readyState !== WebSocket.OPEN) {
        setErrorMessage('WebSocket disconnected before answer could be sent.')
        return
      }

      const buffer = await audioBlob.arrayBuffer()
      const format = mimeType.includes('ogg') ? 'ogg' : 'webm'
      ws.send(buffer)
      ws.send(JSON.stringify({ type: 'submit_audio', format }))
    }

    recorder.stop()
  }, [stopLiveCaptions, stopTimer])

  const enterRealLobby = useCallback(
    (config) => {
      cleanupMediaAndSocket()
      setErrorMessage('')
      setNoticeMessage('')
      setFinalReport(null)
      setSessionConfig(null)
      sessionConfigRef.current = null
      setLobbyConfig(config)
      lobbyConfigRef.current = config
    },
    [cleanupMediaAndSocket],
  )

  const cancelRealLobby = useCallback(() => {
    setLobbyConfig(null)
    lobbyConfigRef.current = null
  }, [])

  const joinFromLobby = useCallback(
    (preAcquiredStream = null) => {
      const cfg = lobbyConfigRef.current
      if (!cfg) return
      startInterview(cfg, preAcquiredStream)
    },
    [startInterview],
  )

  const toggleMicMute = useCallback(() => {
    const stream = mediaStreamRef.current
    setIsMicMuted((prev) => {
      const next = !prev
      if (stream) {
        stream.getAudioTracks().forEach((track) => {
          track.enabled = !next
        })
      }
      if (next) {
        setSilenceProgress(0)
        setLiveVolume(0)
      }
      return next
    })
  }, [])

  // Hands-free Web Audio API turn detector (Real Mode only): auto-starts mic and
  // auto-submits after ~2.2s continuous silence once candidate has spoken.
  useEffect(() => {
    const canListen =
      sessionConfig?.mode === 'real' &&
      handsFreeEnabled &&
      micAvailable &&
      !isMicMuted &&
      !isAiSpeaking &&
      mediaStream &&
      mediaStream.getAudioTracks().length > 0 &&
      (interviewState === 'WAITING_FOR_USER' || interviewState === 'USER_SPEAKING')

    if (!canListen) {
      return undefined
    }

    const AudioCtx = window.AudioContext || window.webkitAudioContext
    if (!AudioCtx) {
      return undefined
    }

    let cancelled = false
    const audioOnlyStream = new MediaStream(mediaStream.getAudioTracks())
    const audioCtx = new AudioCtx()
    if (audioCtx.state === 'suspended') {
      audioCtx.resume().catch(() => {})
    }

    const source = audioCtx.createMediaStreamSource(audioOnlyStream)
    const analyser = audioCtx.createAnalyser()
    analyser.fftSize = 1024
    source.connect(analyser)

    const buffer = new Float32Array(analyser.fftSize)
    const mountedAt = performance.now()
    const echoGuardMs = 450
    const speechRmsThreshold = 0.02
    const minSpeechDurationMs = 320
    const autoSubmitSilenceMs = 2200

    let autoStartTriggered = false
    let hasSpoken = false
    let speechMs = 0
    let silenceStart = null

    const intervalId = setInterval(() => {
      if (cancelled) return

      analyser.getFloatTimeDomainData(buffer)
      let sumSquares = 0
      for (let i = 0; i < buffer.length; i += 1) {
        sumSquares += buffer[i] * buffer[i]
      }
      const rms = Math.sqrt(sumSquares / buffer.length)
      setLiveVolume(Math.min(100, Math.round(rms * 420)))

      if (performance.now() - mountedAt < echoGuardMs) {
        return
      }

      if (!autoStartTriggered && !mediaRecorderRef.current) {
        autoStartTriggered = true
        startRecording()
        return
      }

      const activeRecorder = mediaRecorderRef.current
      if (!activeRecorder || activeRecorder.state !== 'recording') {
        return
      }

      if (rms >= speechRmsThreshold) {
        speechMs += 80
        if (speechMs >= minSpeechDurationMs) {
          hasSpoken = true
        }
        silenceStart = null
        setSilenceProgress(0)
      } else if (hasSpoken) {
        if (silenceStart === null) {
          silenceStart = performance.now()
        }
        const elapsed = performance.now() - silenceStart
        setSilenceProgress(
          Math.min(100, Math.round((elapsed / autoSubmitSilenceMs) * 100)),
        )
        if (elapsed >= autoSubmitSilenceMs) {
          hasSpoken = false
          silenceStart = null
          setSilenceProgress(0)
          stopAndSubmitRecording()
        }
      }
    }, 80)

    return () => {
      cancelled = true
      clearInterval(intervalId)
      try {
        source.disconnect()
        analyser.disconnect()
      } catch {
        // Ignore already disconnected nodes
      }
      audioCtx.close().catch(() => {})
    }
  }, [
    handsFreeEnabled,
    interviewState,
    isAiSpeaking,
    isMicMuted,
    mediaStream,
    micAvailable,
    sessionConfig?.mode,
    startRecording,
    stopAndSubmitRecording,
  ])

  // Live active interview elapsed timer (pauses automatically when state is PAUSED)
  useEffect(() => {
    if (
      !sessionConfig ||
      interviewState === 'IDLE' ||
      interviewState === 'PAUSED' ||
      interviewState === 'COMPLETED'
    ) {
      return undefined
    }
    const tick = setInterval(() => {
      setElapsedSeconds((sec) => sec + 1)
    }, 1000)
    return () => clearInterval(tick)
  }, [interviewState, sessionConfig])

  // Lightweight periodic Ollama & AI service status check during active call
  useEffect(() => {
    if (!sessionConfig || interviewState === 'COMPLETED') {
      return undefined
    }
    let active = true
    const check = async () => {
      try {
        const res = await aiHttpClient.get('/health')
        if (active) {
          setOllamaOnline(res.data?.ollama_status === 'online')
        }
      } catch {
        if (active) setOllamaOnline(false)
      }
    }
    check()
    const timer = setInterval(check, 15000)
    return () => {
      active = false
      clearInterval(timer)
    }
  }, [interviewState, sessionConfig])

  const pauseInterview = useCallback(() => {
    stopAudioPlayback()
    stopLiveCaptions()
    if (
      mediaRecorderRef.current &&
      mediaRecorderRef.current.state !== 'inactive'
    ) {
      stopTimer()
      mediaRecorderRef.current.onstop = null
      mediaRecorderRef.current.stop()
      mediaRecorderRef.current = null
      audioChunksRef.current = []
      setIsRecording(false)
      setRecordingSeconds(0)
    }
    setSilenceProgress(0)
    setLiveVolume(0)
    sendJson({ type: 'pause_session' })
  }, [sendJson, stopAudioPlayback, stopLiveCaptions, stopTimer])

  const resumeInterview = useCallback(() => {
    sendJson({ type: 'resume_session' })
  }, [sendJson])

  const submitTextAnswer = useCallback(
    (text) => {
      const trimmed = text.trim()
      if (!trimmed) return
      setNoticeMessage('')
      appendMessage({
        id: `user-${Date.now()}-${messagesRef.current.length}`,
        role: 'user',
        text: trimmed,
      })
      sendJson({ type: 'submit_text', text: trimmed })
    },
    [appendMessage, sendJson],
  )

  const sendVideoFrame = useCallback(
    (imageBase64) => {
      if (!imageBase64) return
      sendJson({ type: 'video_frame', image_base64: imageBase64 })
    },
    [sendJson],
  )

  const endInterviewEarly = useCallback(() => {
    stopAudioPlayback()
    stopLiveCaptions()
    pendingNotifyRef.current = false
    if (isRecording) {
      stopTimer()
      if (
        mediaRecorderRef.current &&
        mediaRecorderRef.current.state !== 'inactive'
      ) {
        mediaRecorderRef.current.onstop = null
        mediaRecorderRef.current.stop()
      }
      mediaRecorderRef.current = null
      setIsRecording(false)
    }
    setSilenceProgress(0)
    setLiveVolume(0)
    sendJson({ type: 'end_session' })
  }, [isRecording, sendJson, stopAudioPlayback, stopLiveCaptions, stopTimer])

  const resetInterview = useCallback(() => {
    cleanupMediaAndSocket()
    setConnectionStatus('disconnected')
    setInterviewState('IDLE')
    setLobbyConfig(null)
    lobbyConfigRef.current = null
    setSessionConfig(null)
    sessionConfigRef.current = null
    setMessages([])
    messagesRef.current = []
    setPracticeFeedback(null)
    setFinalReport(null)
    setSaveStatus('guest')
    setCurrentQuestion('')
    setErrorMessage('')
    setNoticeMessage('')
    setVisionStatus(null)
    setHandsFreeEnabled(true)
    setElapsedSeconds(0)
    setLiveTranscript('')
    setAudioPlayBlocked(false)
    setOllamaOnline(true)
  }, [cleanupMediaAndSocket])

  return {
    connectionStatus,
    ollamaOnline,
    interviewState,
    lobbyConfig,
    sessionConfig,
    currentQuestion,
    difficulty,
    isFollowUp,
    messages,
    practiceFeedback,
    finalReport,
    saveStatus,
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
    enterRealLobby,
    cancelRealLobby,
    joinFromLobby,
    startInterview,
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
  }
}
