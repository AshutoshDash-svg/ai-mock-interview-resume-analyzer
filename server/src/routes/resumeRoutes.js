import fs from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import express from 'express'
import multer from 'multer'
import { createAuthMiddleware } from '../middleware/authMiddleware.js'
import { Resume } from '../models/Resume.js'
import { User } from '../models/User.js'

const __filename = fileURLToPath(import.meta.url)
const __dirname = path.dirname(__filename)
const DEFAULT_UPLOADS_DIR = path.resolve(__dirname, '../../uploads')

const upload = multer({
  storage: multer.memoryStorage(),
  limits: { fileSize: 5 * 1024 * 1024 },
  fileFilter(_req, file, cb) {
    const isPdfName = (file.originalname || '').toLowerCase().endsWith('.pdf')
    const isPdfMime = file.mimetype === 'application/pdf' || file.mimetype === 'application/octet-stream'
    if (!isPdfName || !isPdfMime) {
      return cb(new Error('Only PDF resume files (.pdf) are allowed.'))
    }
    return cb(null, true)
  },
})

async function defaultAnalyzeResume({ buffer, originalName, jobRole, jobDescription }) {
  const aiServiceUrl = (process.env.AI_SERVICE_URL || 'http://127.0.0.1:8000').replace(/\/$/, '')
  const form = new FormData()
  form.append('file', new Blob([buffer], { type: 'application/pdf' }), originalName)
  form.append('job_role', jobRole)
  form.append('job_description', jobDescription)

  let response
  try {
    response = await fetch(`${aiServiceUrl}/ai/analyze-resume`, {
      method: 'POST',
      body: form,
    })
  } catch {
    const err = new Error(`Cannot reach AI Resume Analyzer at ${aiServiceUrl}. Is Uvicorn running?`)
    err.statusCode = 503
    throw err
  }

  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    const err = new Error(data.detail || 'AI resume analysis failed.')
    err.statusCode = response.status
    throw err
  }
  return data
}

export function createResumeRouter({
  UserModel = User,
  ResumeModel = Resume,
  analyzeResumeFn = defaultAnalyzeResume,
  uploadsDir = DEFAULT_UPLOADS_DIR,
} = {}) {
  const router = express.Router()
  const authGuard = createAuthMiddleware(UserModel)

  router.post('/analyze', authGuard, upload.single('resume'), async (req, res, next) => {
    try {
      if (!req.file) {
        return res.status(400).json({ error: 'Please attach a PDF file under the "resume" field.' })
      }
      if (!req.file.buffer.subarray(0, 4).equals(Buffer.from('%PDF'))) {
        return res.status(400).json({ error: 'Uploaded file does not have a valid PDF signature.' })
      }

      const jobRole = String(req.body?.jobRole || req.user?.targetRole || 'Software Engineer').trim()
      const jobDescription = String(req.body?.jobDescription || '').trim()
      const originalName = req.file.originalname || 'resume.pdf'

      const aiAnalysis = await analyzeResumeFn({
        buffer: req.file.buffer,
        originalName,
        jobRole,
        jobDescription,
      })

      await fs.mkdir(uploadsDir, { recursive: true })
      const safeBase = originalName.replace(/[^a-zA-Z0-9._-]/g, '_')
      const savedFilePath = path.join(uploadsDir, `${req.user._id}-${Date.now()}-${safeBase}`)
      await fs.writeFile(savedFilePath, req.file.buffer)

      const resumeDoc = await ResumeModel.create({
        userId: req.user._id,
        originalFileName: originalName,
        storedFilePath: savedFilePath,
        jobRole: aiAnalysis.jobRole || jobRole,
        jobDescription,
        overallScore: aiAnalysis.overallScore,
        breakdown: aiAnalysis.breakdown,
        parsedData: aiAnalysis.parsedData,
        targetSkills: aiAnalysis.targetSkills || [],
        matchedSkills: aiAnalysis.matchedSkills || [],
        missingSkills: aiAnalysis.missingSkills || [],
        suggestions: aiAnalysis.suggestions || [],
        interviewResumeSummary: aiAnalysis.interviewResumeSummary || '',
      })

      return res.status(201).json({ resume: resumeDoc })
    } catch (error) {
      return next(error)
    }
  })

  router.get('/', authGuard, async (req, res, next) => {
    try {
      const resumes = await ResumeModel.find({ userId: req.user._id }).sort({ createdAt: -1 })
      return res.json({ resumes })
    } catch (error) {
      return next(error)
    }
  })

  router.get('/:id', authGuard, async (req, res, next) => {
    try {
      const resume = await ResumeModel.findOne({ _id: req.params.id, userId: req.user._id })
      if (!resume) {
        return res.status(404).json({ error: 'Resume analysis not found.' })
      }
      return res.json({ resume })
    } catch (error) {
      return next(error)
    }
  })

  router.delete('/:id', authGuard, async (req, res, next) => {
    try {
      const deleted = await ResumeModel.findOneAndDelete({
        _id: req.params.id,
        userId: req.user._id,
      })
      if (!deleted) {
        return res.status(404).json({ error: 'Resume analysis not found.' })
      }
      if (deleted.storedFilePath) {
        await fs.unlink(deleted.storedFilePath).catch(() => {})
      }
      return res.json({ message: 'Resume deleted.' })
    } catch (error) {
      return next(error)
    }
  })

  return router
}
