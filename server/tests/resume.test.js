import assert from 'node:assert/strict'
import fs from 'node:fs/promises'
import os from 'node:os'
import path from 'node:path'
import test from 'node:test'
import { createApp } from '../src/app.js'

function createInMemoryModels() {
  const users = []
  const resumes = []
  let uSeq = 1
  let rSeq = 1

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

  const ResumeModel = {
    async create(data) {
      const doc = { _id: `r-${rSeq++}`, ...data, createdAt: new Date().toISOString() }
      resumes.push(doc)
      return doc
    },
    find(query) {
      const matches = resumes.filter((r) => String(r.userId) === String(query.userId))
      return {
        sort() {
          return Promise.resolve([...matches].reverse())
        },
      }
    },
    async findOne(query) {
      return (
        resumes.find(
          (r) => String(r._id) === String(query._id) && String(r.userId) === String(query.userId),
        ) || null
      )
    },
    async findOneAndDelete(query) {
      const idx = resumes.findIndex(
        (r) => String(r._id) === String(query._id) && String(r.userId) === String(query.userId),
      )
      if (idx === -1) return null
      const [removed] = resumes.splice(idx, 1)
      return removed
    },
  }

  return { UserModel, ResumeModel }
}

test('resume upload requires auth, validates PDF, calls AI analyzer, and lists saved resumes', async () => {
  const { UserModel, ResumeModel } = createInMemoryModels()
  const tmpUploads = await fs.mkdtemp(path.join(os.tmpdir(), 'resume-uploads-'))

  const mockAnalyze = async ({ originalName, jobRole }) => ({
    fileName: originalName,
    jobRole,
    overallScore: 84.5,
    breakdown: {
      skillMatchScore: 34,
      semanticSimilarityScore: 30.5,
      completenessScore: 20,
      cosineSimilarityRaw: 0.871,
    },
    parsedData: {
      contact: { email: 'test@example.com', phone: '', hasLinkedIn: false, hasGitHub: true },
      skills: ['Python', 'FastAPI', 'MongoDB'],
      education: ['BTech CS'],
      projects: ['AI Interview'],
      experience: [],
      quantifiableMetricsCount: 2,
    },
    targetSkills: ['Python', 'FastAPI', 'MongoDB'],
    matchedSkills: ['Python', 'FastAPI', 'MongoDB'],
    missingSkills: [],
    suggestions: ['Strong alignment!'],
    interviewResumeSummary: 'Target Role: Backend | Skills: Python, FastAPI, MongoDB',
  })

  const app = createApp({
    UserModel,
    ResumeModel,
    analyzeResumeFn: mockAnalyze,
    uploadsDir: tmpUploads,
  })
  const server = await new Promise((resolve) => {
    const s = app.listen(0, '127.0.0.1', () => resolve(s))
  })
  const baseUrl = `http://127.0.0.1:${server.address().port}`

  try {
    // Register user for JWT
    const regRes = await fetch(`${baseUrl}/api/auth/register`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name: 'Priya',
        email: 'priya@example.com',
        password: 'password123',
      }),
    })
    const { token } = await regRes.json()

    // 1. Unauthenticated upload rejected
    const unauthRes = await fetch(`${baseUrl}/api/resumes/analyze`, { method: 'POST' })
    assert.equal(unauthRes.status, 401)

    // 2. Non-PDF file rejected
    const badForm = new FormData()
    badForm.append('resume', new Blob(['hello'], { type: 'text/plain' }), 'notes.txt')
    const badRes = await fetch(`${baseUrl}/api/resumes/analyze`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` },
      body: badForm,
    })
    assert.equal(badRes.status, 400)

    // 3. Valid PDF analyzed and saved
    const pdfForm = new FormData()
    pdfForm.append('resume', new Blob(['%PDF-1.4 sample'], { type: 'application/pdf' }), 'cv.pdf')
    pdfForm.append('jobRole', 'Python Backend Developer')
    pdfForm.append('jobDescription', 'Python, FastAPI, MongoDB')

    const okRes = await fetch(`${baseUrl}/api/resumes/analyze`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` },
      body: pdfForm,
    })
    assert.equal(okRes.status, 201)
    const { resume } = await okRes.json()
    assert.equal(resume.overallScore, 84.5)
    assert.equal(resume.originalFileName, 'cv.pdf')

    // 4. List saved resumes returns the uploaded record
    const listRes = await fetch(`${baseUrl}/api/resumes`, {
      headers: { Authorization: `Bearer ${token}` },
    })
    assert.equal(listRes.status, 200)
    const listBody = await listRes.json()
    assert.equal(listBody.resumes.length, 1)
    assert.equal(listBody.resumes[0]._id, resume._id)
  } finally {
    await new Promise((resolve) => server.close(resolve))
    await fs.rm(tmpUploads, { recursive: true, force: true })
  }
})
