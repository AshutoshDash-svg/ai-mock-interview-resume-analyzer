import assert from 'node:assert/strict'
import test from 'node:test'
import { createApp } from '../src/app.js'

function createInMemoryStores() {
  const users = []
  const interviews = []
  let uSeq = 1
  let iSeq = 1

  const UserModel = {
    findOne(query) {
      const found = users.find((u) => u.email === query.email) || null
      const result = found ? { ...found } : null
      return {
        select: () => Promise.resolve(result),
        then: (res, rej) => Promise.resolve(result).then(res, rej),
      }
    },
    async findById(id) {
      const found = users.find((u) => String(u._id) === String(id)) || null
      return found ? { ...found } : null
    },
    async create(data) {
      const doc = { _id: `u-${uSeq++}`, ...data, createdAt: new Date().toISOString() }
      users.push(doc)
      return doc
    },
  }

  const InterviewModel = {
    async create(data) {
      const doc = { _id: `int-${iSeq++}`, ...data, createdAt: new Date().toISOString() }
      interviews.push(doc)
      return doc
    },
    find(query) {
      const matches = interviews.filter((s) => String(s.userId) === String(query.userId))
      return {
        sort() {
          return Promise.resolve([...matches].reverse())
        },
      }
    },
    async findOne(query) {
      return (
        interviews.find(
          (s) => String(s._id) === String(query._id) && String(s.userId) === String(query.userId),
        ) || null
      )
    },
    async findOneAndDelete(query) {
      const idx = interviews.findIndex(
        (s) => String(s._id) === String(query._id) && String(s.userId) === String(query.userId),
      )
      if (idx === -1) return null
      const [removed] = interviews.splice(idx, 1)
      return removed
    },
  }

  return { UserModel, InterviewModel }
}

test('saves completed interview report and computes user history stats', async () => {
  const { UserModel, InterviewModel } = createInMemoryStores()
  const app = createApp({ UserModel, InterviewModel })
  const server = await new Promise((resolve) => {
    const s = app.listen(0, '127.0.0.1', () => resolve(s))
  })
  const baseUrl = `http://127.0.0.1:${server.address().port}`

  try {
    const regRes = await fetch(`${baseUrl}/api/auth/register`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name: 'Ashutosh',
        email: 'ashutosh@example.com',
        password: 'password123',
      }),
    })
    const { token } = await regRes.json()

    // Save 2 completed sessions
    for (const overall of [6.5, 8.5]) {
      const saveRes = await fetch(`${baseUrl}/api/interviews`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          report: {
            session_id: `sess-${overall}`,
            job_role: 'Software Engineer',
            mode: 'practice',
            final_difficulty: 'medium',
            total_turns: 3,
            core_questions_covered: 2,
            average_scores: { overall, technical_correctness: overall },
            speech_summary: {
              spoken_turns: 3,
              average_wpm: 140,
              total_filler_words: 2,
              total_pauses: 1,
              clarity_summary: 'Clear & Expressive',
            },
            vision_summary: {
              frames_analyzed: 12,
              face_presence_pct: 91.7,
              screen_attention_pct: 83.3,
              posture_upright_pct: 90.5,
              avg_head_turn_deg: 6.4,
              engine_used: 'mediapipe',
            },
            hiring_verdict: {
              decision: 'Hired',
              overall_score: overall,
              summary: 'Strong technical depth with confident pacing.',
              decision_reasons: ['Clear system explanations'],
              weak_areas: ['Indexing depth'],
              improvement_plan: ['Practice query indexing'],
            },
            communication_analysis: {
              talking_style: 'Balanced conversational pace (140 WPM)',
              tone_and_professionalism: 'Confident and composed.',
              clarity_and_structure: 'Structured answers.',
              delivery_feedback: '140 WPM with 2 fillers and 1 pause.',
              style_improvements: ['Keep giving latency numbers.'],
            },
            question_reviews: [
              {
                turn_index: 1,
                core_question_number: 1,
                is_follow_up: false,
                difficulty: 'medium',
                question_text: 'Tell me about REST APIs.',
                user_transcript: 'REST APIs use stateless HTTP verbs.',
                overall_score: overall,
                scores: { technical_correctness: overall },
                incorrect_statements: [],
                missing_concepts: ['Indexing'],
                ideal_explanation: 'Stateless HTTP resources and status codes.',
              },
            ],
            mistakes_to_review: [],
            missing_concepts_to_study: ['Indexing'],
          },
          transcript: [{ role: 'ai', text: 'Tell me about REST APIs.' }],
        }),
      })
      assert.equal(saveRes.status, 201)
    }

    const histRes = await fetch(`${baseUrl}/api/interviews`, {
      headers: { Authorization: `Bearer ${token}` },
    })
    assert.equal(histRes.status, 200)
    const body = await histRes.json()
    assert.equal(body.sessions.length, 2)
    assert.equal(body.stats.totalInterviews, 2)
    assert.equal(body.stats.averageOverallScore, 7.5)
    assert.equal(body.stats.bestOverallScore, 8.5)
    assert.equal(body.stats.averageWpm, 140)
    assert.equal(body.sessions[0].visionSummary.face_presence_pct, 91.7)
    assert.equal(body.sessions[0].visionSummary.posture_upright_pct, 90.5)
    assert.equal(body.sessions[0].speechSummary.total_pauses, 1)
    assert.equal(body.sessions[0].hiringVerdict.decision, 'Hired')
    assert.equal(
      body.sessions[0].communicationAnalysis.talking_style,
      'Balanced conversational pace (140 WPM)',
    )
    assert.equal(body.sessions[0].questionReviews.length, 1)
  } finally {
    await new Promise((resolve) => server.close(resolve))
  }
})
