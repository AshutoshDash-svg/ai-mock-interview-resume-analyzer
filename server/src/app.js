import cors from 'cors'
import express from 'express'
import mongoose from 'mongoose'
import multer from 'multer'
import { createAuthRouter } from './routes/authRoutes.js'
import { createInterviewRouter } from './routes/interviewRoutes.js'
import { createResumeRouter } from './routes/resumeRoutes.js'

const READY_STATE_LABELS = {
  0: 'disconnected',
  1: 'connected',
  2: 'connecting',
  3: 'disconnecting',
}

export function createApp({
  UserModel,
  ResumeModel,
  InterviewModel,
  analyzeResumeFn,
  uploadsDir,
} = {}) {
  const app = express()

  app.use(
    cors({
      origin(origin, callback) {
        // Allow requests with no origin (curl/PowerShell/Postman) or local Vite dev ports
        if (!origin || /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/.test(origin)) {
          return callback(null, true)
        }
        return callback(new Error('Not allowed by CORS'))
      },
      credentials: true,
    }),
  )

  app.use(express.json({ limit: '2mb' }))

  app.get('/api/health', (_req, res) => {
    const dbState = mongoose.connection.readyState
    res.json({
      status: 'ok',
      service: 'express-backend',
      database: READY_STATE_LABELS[dbState] || 'unknown',
      dbName: mongoose.connection.name || 'ai_mock_interview',
    })
  })

  app.use('/api/auth', createAuthRouter(UserModel))
  app.use(
    '/api/resumes',
    createResumeRouter({ UserModel, ResumeModel, analyzeResumeFn, uploadsDir }),
  )
  app.use('/api/interviews', createInterviewRouter({ UserModel, InterviewModel }))

  app.use((req, res) => {
    res.status(404).json({ error: `Route not found: ${req.method} ${req.originalUrl}` })
  })

  app.use((err, _req, res, _next) => {
    console.error('[Express Error]', err.message)
    if (err instanceof multer.MulterError) {
      return res.status(400).json({ error: `Upload error: ${err.message}` })
    }
    const status = err.statusCode || (err.name === 'ValidationError' ? 400 : 500)
    if (err.message?.includes('Only PDF resume files')) {
      return res.status(400).json({ error: err.message })
    }
    return res.status(status).json({ error: err.message || 'Internal server error' })
  })

  return app
}
