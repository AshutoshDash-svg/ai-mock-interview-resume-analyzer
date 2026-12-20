# AI-Based Mock Interview & Resume Analyzer

Full-stack AI-powered mock interview platform with a **real-time conversational voice interviewer**, transparent NLP-based resume ATS analysis, speech/audio analytics, and computer-vision engagement metrics.

## Architecture Overview

- `client/` — React.js + Vite + Tailwind CSS + Axios + WebSocket voice client
- `server/` — Node.js + Express.js + Mongoose (`mongodb://127.0.0.1:27017/ai_mock_interview`) + JWT auth & file upload
- `ai-service/` — Python FastAPI + WebSocket interview engine + Ollama LLM + Whisper STT + Piper TTS + Librosa + OpenCV/MediaPipe
- `docs/` — Architecture diagrams, database schemas, and step-by-step documentation

## Current Progress (Path A: Bottom-Up)

- [x] **Step 1:** Project skeleton, local MongoDB config, schemas/protocol docs, and Conversational Interview State Machine + unit tests
- [ ] **Step 2:** Local AI environment setup & individual tool checks (Ollama, Whisper, Piper TTS, FFmpeg)
- [ ] **Step 3:** Voice & LLM modules integration
- [ ] **Step 4:** FastAPI WebSocket real-time interview server
- [ ] **Step 5:** React Real-Time Voice Studio UI
- [ ] **Step 6:** Express backend, JWT auth, MongoDB persistence & Resume ATS Analyzer
