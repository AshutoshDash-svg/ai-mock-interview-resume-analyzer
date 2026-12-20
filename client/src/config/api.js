import axios from 'axios'

export const AI_HTTP_URL =
  import.meta.env.VITE_AI_HTTP_URL || 'http://127.0.0.1:8000'

export const AI_WS_URL =
  import.meta.env.VITE_AI_WS_URL || 'ws://127.0.0.1:8000'

export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:5000'

export const AUTH_TOKEN_KEY = 'ai_interview_auth_token'

export const aiHttpClient = axios.create({
  baseURL: AI_HTTP_URL,
  timeout: 6000,
})

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 25000,
})

apiClient.interceptors.request.use((config) => {
  const token = localStorage.getItem(AUTH_TOKEN_KEY)
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})
