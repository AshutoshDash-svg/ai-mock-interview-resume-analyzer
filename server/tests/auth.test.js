import assert from 'node:assert/strict'
import test from 'node:test'
import bcrypt from 'bcryptjs'
import { createApp } from '../src/app.js'

function createInMemoryUserModel() {
  const records = []
  let seq = 1

  return {
    findOne(query) {
      const found = records.find((u) => u.email === query.email) || null
      // Synchronous thenable mimics Mongoose Query so .select() can chain before await
      const result = found ? { ...found } : null
      return {
        select() {
          return Promise.resolve(result)
        },
        then(resolve, reject) {
          return Promise.resolve(result).then(resolve, reject)
        },
      }
    },
    async findById(id) {
      const found = records.find((u) => String(u._id) === String(id)) || null
      return found ? { ...found } : null
    },
    async create(data) {
      const doc = {
        _id: `user-${seq++}`,
        name: data.name,
        email: data.email,
        passwordHash: data.passwordHash,
        targetRole: data.targetRole,
        createdAt: new Date().toISOString(),
      }
      records.push(doc)
      return doc
    },
  }
}

async function withTestServer(run) {
  const UserModel = createInMemoryUserModel()
  const app = createApp({ UserModel })
  const server = await new Promise((resolve) => {
    const s = app.listen(0, '127.0.0.1', () => resolve(s))
  })
  const { port } = server.address()
  const baseUrl = `http://127.0.0.1:${port}`
  try {
    await run(baseUrl, UserModel)
  } finally {
    await new Promise((resolve) => server.close(resolve))
  }
}

test('GET /api/health returns service status', async () => {
  await withTestServer(async (baseUrl) => {
    const res = await fetch(`${baseUrl}/api/health`)
    assert.equal(res.status, 200)
    const body = await res.json()
    assert.equal(body.status, 'ok')
    assert.equal(body.service, 'express-backend')
  })
})

test('register -> login -> /me JWT auth flow works end-to-end', async () => {
  await withTestServer(async (baseUrl, UserModel) => {
    // 1. Register
    const regRes = await fetch(`${baseUrl}/api/auth/register`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name: 'Aarav Sharma',
        email: 'aarav@example.com',
        password: 'password123',
        targetRole: 'ML Engineer',
      }),
    })
    assert.equal(regRes.status, 201)
    const regBody = await regRes.json()
    assert.ok(regBody.token)
    assert.equal(regBody.user.email, 'aarav@example.com')
    assert.equal(regBody.user.passwordHash, undefined)

    // Verify password was actually hashed with bcrypt
    const stored = await UserModel.findOne({ email: 'aarav@example.com' }).select('+passwordHash')
    assert.notEqual(stored.passwordHash, 'password123')
    assert.equal(await bcrypt.compare('password123', stored.passwordHash), true)

    // 2. Duplicate registration returns 409 Conflict
    const dupRes = await fetch(`${baseUrl}/api/auth/register`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name: 'Aarav Duplicate',
        email: 'aarav@example.com',
        password: 'password123',
      }),
    })
    assert.equal(dupRes.status, 409)

    // 3. Wrong password returns 401
    const badLogin = await fetch(`${baseUrl}/api/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email: 'aarav@example.com', password: 'wrong' }),
    })
    assert.equal(badLogin.status, 401)

    // 4. Valid login returns fresh token
    const loginRes = await fetch(`${baseUrl}/api/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email: 'aarav@example.com', password: 'password123' }),
    })
    assert.equal(loginRes.status, 200)
    const loginBody = await loginRes.json()

    // 5. Protected /me works with Bearer token and blocks missing token
    const unauthRes = await fetch(`${baseUrl}/api/auth/me`)
    assert.equal(unauthRes.status, 401)

    const meRes = await fetch(`${baseUrl}/api/auth/me`, {
      headers: { Authorization: `Bearer ${loginBody.token}` },
    })
    assert.equal(meRes.status, 200)
    const meBody = await meRes.json()
    assert.equal(meBody.user.name, 'Aarav Sharma')
  })
})
