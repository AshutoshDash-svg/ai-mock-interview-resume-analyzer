import express from 'express'
import { createAuthMiddleware } from '../middleware/authMiddleware.js'
import { InterviewSession } from '../models/InterviewSession.js'
import { User } from '../models/User.js'

function computeHistoryStats(sessions) {
  if (!sessions.length) {
    return {
      totalInterviews: 0,
      averageOverallScore: 0,
      bestOverallScore: 0,
      averageWpm: 0,
    }
  }

  const scores = sessions.map((s) => Number(s.averageScores?.overall || 0))
  const avgScore = Number(
    (scores.reduce((sum, val) => sum + val, 0) / scores.length).toFixed(2),
  )
  const bestScore = Number(Math.max(...scores).toFixed(2))

  const spokenSessions = sessions.filter((s) => Number(s.speechSummary?.average_wpm || 0) > 0)
  const avgWpm = spokenSessions.length
    ? Number(
        (
          spokenSessions.reduce(
            (sum, s) => sum + Number(s.speechSummary.average_wpm || 0),
            0,
          ) / spokenSessions.length
        ).toFixed(1),
      )
    : 0

  return {
    totalInterviews: sessions.length,
    averageOverallScore: avgScore,
    bestOverallScore: bestScore,
    averageWpm: avgWpm,
  }
}

export function createInterviewRouter({
  UserModel = User,
  InterviewModel = InterviewSession,
} = {}) {
  const router = express.Router()
  const authGuard = createAuthMiddleware(UserModel)

  router.post('/', authGuard, async (req, res, next) => {
    try {
      const body = req.body || {}
      const report = body.report || body
      const jobRole = String(report.job_role || body.jobRole || '').trim()
      const mode = String(report.mode || body.mode || '').toLowerCase()

      if (!jobRole) {
        return res.status(400).json({ error: 'job_role is required.' })
      }
      if (!['practice', 'real'].includes(mode)) {
        return res.status(400).json({ error: 'mode must be practice or real.' })
      }

      const sessionDoc = await InterviewModel.create({
        userId: req.user._id,
        resumeId: body.resumeId || null,
        sessionId: String(report.session_id || body.sessionId || `sess-${Date.now()}`),
        jobRole,
        mode,
        finalDifficulty: report.final_difficulty || 'medium',
        totalTurns: Number(report.total_turns || 0),
        coreQuestionsCovered: Number(report.core_questions_covered || 0),
        averageScores: report.average_scores || {},
        speechSummary: report.speech_summary || {},
        visionSummary: report.vision_summary || {},
        hiringVerdict: report.hiring_verdict || undefined,
        communicationAnalysis: report.communication_analysis || undefined,
        questionReviews: Array.isArray(report.question_reviews)
          ? report.question_reviews
          : [],
        mistakesToReview: Array.isArray(report.mistakes_to_review)
          ? report.mistakes_to_review
          : [],
        missingConceptsToStudy: Array.isArray(report.missing_concepts_to_study)
          ? report.missing_concepts_to_study
          : [],
        transcript: Array.isArray(body.transcript) ? body.transcript : [],
      })

      return res.status(201).json({ session: sessionDoc })
    } catch (error) {
      return next(error)
    }
  })

  router.get('/', authGuard, async (req, res, next) => {
    try {
      const sessions = await InterviewModel.find({ userId: req.user._id }).sort({
        createdAt: -1,
      })
      return res.json({
        sessions,
        stats: computeHistoryStats(sessions),
      })
    } catch (error) {
      return next(error)
    }
  })

  router.get('/:id', authGuard, async (req, res, next) => {
    try {
      const session = await InterviewModel.findOne({
        _id: req.params.id,
        userId: req.user._id,
      })
      if (!session) {
        return res.status(404).json({ error: 'Interview session not found.' })
      }
      return res.json({ session })
    } catch (error) {
      return next(error)
    }
  })

  router.delete('/:id', authGuard, async (req, res, next) => {
    try {
      const deleted = await InterviewModel.findOneAndDelete({
        _id: req.params.id,
        userId: req.user._id,
      })
      if (!deleted) {
        return res.status(404).json({ error: 'Interview session not found.' })
      }
      return res.json({ message: 'Interview session deleted.' })
    } catch (error) {
      return next(error)
    }
  })

  return router
}
