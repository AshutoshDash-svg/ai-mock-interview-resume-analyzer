import { useEffect } from 'react'

/**
 * Periodically capture a lightweight 320x240 JPEG webcam frame for OpenCV/MediaPipe.
 * Shared across Practice and Real Interview views to avoid duplicated canvas timers.
 */
export function useWebcamSampler({
  videoRef,
  hasVideo,
  interviewState,
  sendVideoFrame,
  intervalMs = 2000,
}) {
  useEffect(() => {
    if (
      !hasVideo ||
      interviewState === 'IDLE' ||
      interviewState === 'PAUSED' ||
      interviewState === 'COMPLETED'
    ) {
      return undefined
    }

    const canvas = document.createElement('canvas')
    canvas.width = 320
    canvas.height = 240
    const ctx = canvas.getContext('2d')

    const timer = setInterval(() => {
      const video = videoRef.current
      if (!video || !ctx || video.readyState < 2) return
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height)
      const dataUrl = canvas.toDataURL('image/jpeg', 0.6)
      sendVideoFrame(dataUrl)
    }, intervalMs)

    return () => {
      clearInterval(timer)
    }
  }, [hasVideo, intervalMs, interviewState, sendVideoFrame, videoRef])
}
