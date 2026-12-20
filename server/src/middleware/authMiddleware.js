import jwt from 'jsonwebtoken'
import { User } from '../models/User.js'

export function getJwtSecret() {
  return process.env.JWT_SECRET || 'dev_local_jwt_secret_change_later_2026'
}

export function createAuthMiddleware(UserModel = User) {
  return async function requireAuth(req, res, next) {
    const authHeader = req.headers.authorization || ''
    if (!authHeader.startsWith('Bearer ')) {
      return res.status(401).json({
        error: 'Authentication required. Missing Bearer token.',
      })
    }

    const token = authHeader.slice(7).trim()
    if (!token) {
      return res.status(401).json({ error: 'Authentication token is empty.' })
    }

    try {
      const payload = jwt.verify(token, getJwtSecret())
      const user = await UserModel.findById(payload.sub)
      if (!user) {
        return res.status(401).json({ error: 'User account no longer exists.' })
      }
      req.user = user
      return next()
    } catch {
      return res.status(401).json({ error: 'Invalid or expired authentication token.' })
    }
  }
}

export const requireAuth = createAuthMiddleware(User)
