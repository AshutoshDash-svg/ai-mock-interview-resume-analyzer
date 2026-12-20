import bcrypt from 'bcryptjs'
import express from 'express'
import jwt from 'jsonwebtoken'
import { createAuthMiddleware, getJwtSecret } from '../middleware/authMiddleware.js'
import { User } from '../models/User.js'

function signUserToken(user) {
  return jwt.sign(
    {
      sub: String(user._id),
      email: user.email,
      name: user.name,
    },
    getJwtSecret(),
    { expiresIn: process.env.JWT_EXPIRES_IN || '7d' },
  )
}

function formatSafeUser(user) {
  return {
    id: String(user._id),
    name: user.name,
    email: user.email,
    targetRole: user.targetRole,
    createdAt: user.createdAt,
  }
}

export function createAuthRouter(UserModel = User) {
  const router = express.Router()
  const authGuard = createAuthMiddleware(UserModel)

  router.post('/register', async (req, res, next) => {
    try {
      const name = String(req.body?.name || '').trim()
      const email = String(req.body?.email || '').trim().toLowerCase()
      const password = String(req.body?.password || '')
      const targetRole = String(req.body?.targetRole || 'Software Engineer').trim()

      if (name.length < 2) {
        return res.status(400).json({ error: 'Name must be at least 2 characters.' })
      }
      if (!/^\S+@\S+\.\S+$/.test(email)) {
        return res.status(400).json({ error: 'Please provide a valid email address.' })
      }
      if (password.length < 6) {
        return res.status(400).json({ error: 'Password must be at least 6 characters.' })
      }

      const existing = await UserModel.findOne({ email })
      if (existing) {
        return res.status(409).json({ error: 'An account with this email already exists.' })
      }

      const passwordHash = await bcrypt.hash(password, 10)
      const user = await UserModel.create({
        name,
        email,
        passwordHash,
        targetRole: targetRole || 'Software Engineer',
      })

      return res.status(201).json({
        token: signUserToken(user),
        user: formatSafeUser(user),
      })
    } catch (error) {
      return next(error)
    }
  })

  router.post('/login', async (req, res, next) => {
    try {
      const email = String(req.body?.email || '').trim().toLowerCase()
      const password = String(req.body?.password || '')

      if (!email || !password) {
        return res.status(400).json({ error: 'Email and password are required.' })
      }

      // Explicitly select passwordHash because schema sets select: false by default
      const user = await UserModel.findOne({ email }).select('+passwordHash')
      if (!user) {
        return res.status(401).json({ error: 'Invalid email or password.' })
      }

      const matches = await bcrypt.compare(password, user.passwordHash)
      if (!matches) {
        return res.status(401).json({ error: 'Invalid email or password.' })
      }

      return res.json({
        token: signUserToken(user),
        user: formatSafeUser(user),
      })
    } catch (error) {
      return next(error)
    }
  })

  router.get('/me', authGuard, (req, res) => {
    return res.json({ user: formatSafeUser(req.user) })
  })

  return router
}
