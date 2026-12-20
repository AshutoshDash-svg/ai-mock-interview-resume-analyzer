import { useCallback, useEffect, useState } from 'react'
import { AUTH_TOKEN_KEY, apiClient } from '../config/api'
import { AuthContext } from './AuthContext'

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [token, setToken] = useState(() => localStorage.getItem(AUTH_TOKEN_KEY) || '')
  const [loading, setLoading] = useState(() => Boolean(localStorage.getItem(AUTH_TOKEN_KEY)))

  useEffect(() => {
    if (!token) {
      return
    }
    let active = true
    apiClient
      .get('/api/auth/me')
      .then((res) => {
        if (active) {
          setUser(res.data.user)
          setLoading(false)
        }
      })
      .catch(() => {
        if (active) {
          localStorage.removeItem(AUTH_TOKEN_KEY)
          setToken('')
          setUser(null)
          setLoading(false)
        }
      })

    return () => {
      active = false
    }
  }, [token])

  const persistSession = useCallback((nextToken, nextUser) => {
    localStorage.setItem(AUTH_TOKEN_KEY, nextToken)
    setToken(nextToken)
    setUser(nextUser)
    setLoading(false)
  }, [])

  const login = useCallback(
    async (email, password) => {
      const res = await apiClient.post('/api/auth/login', { email, password })
      persistSession(res.data.token, res.data.user)
      return res.data.user
    },
    [persistSession],
  )

  const register = useCallback(
    async ({ name, email, password, targetRole }) => {
      const res = await apiClient.post('/api/auth/register', {
        name,
        email,
        password,
        targetRole,
      })
      persistSession(res.data.token, res.data.user)
      return res.data.user
    },
    [persistSession],
  )

  const logout = useCallback(() => {
    localStorage.removeItem(AUTH_TOKEN_KEY)
    setToken('')
    setUser(null)
  }, [])

  return (
    <AuthContext.Provider value={{ user, token, loading, login, register, logout }}>
      {children}
    </AuthContext.Provider>
  )
}
