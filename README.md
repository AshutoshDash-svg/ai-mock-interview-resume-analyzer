# AI-Based Mock Interview & Resume Analyzer

A full-stack, **100% local open-source** AI platform that conducts one-to-one voice interviews, evaluates spoken technical and HR answers, tracks communication delivery & optional webcam engagement, and performs transparent NLP/ATS resume matching.

Built with **React 19 + Tailwind CSS**, **Node.js + Express + MongoDB**, and **Python FastAPI + Ollama (`qwen2.5:3b`) + faster-whisper + Piper TTS + Librosa + OpenCV/MediaPipe**.

---

## Key Features

- **Real-Time Conversational Voice Interviewer (WebSockets + Piper TTS + Whisper STT):**
  - Speaks interview questions naturally with CPU Piper TTS (`en_US-lessac-medium.onnx`).
  - Transcribes microphone answers locally using `faster-whisper` (`cpu int8`, zero paid APIs) with resume-keyword `initial_prompt` hints, speaking pace (WPM), filler-word detection, and **Librosa** pause/clarity DSP analysis.
  - Supports **Practice Mode** (immediate coaching, mistakes, and missing-concept explanations after each answer) and **Real Interview Mode** (pre-interview check-in lobby, hands-free ~2.2s silence detection, neutral follow-up probing, and full deferred evaluation report).
  - Supports **Pause / Resume**, live elapsed interview timer, autoplay-block audio fallback, live captions preview, and atomic error recovery.
- **Resume PDF Parser & Transparent ATS Compatibility Scorer:**
  - Layout-aware PDF extraction (`PyMuPDF`), boundary-safe technical skill extraction, and local CPU semantic similarity (`sentence-transformers/all-MiniLM-L6-v2`).
  - Explains ATS score breakdowns (`skillMatchScore`, `semanticSimilarityScore`, `completenessScore`), matched/missing skills, and actionable improvements.
- **Optional Pre-Interview & Session Computer Vision (`OpenCV + MediaPipe`):**
  - Pre-interview lobby readiness check (`POST /ai/check-readiness`) verifies room lighting, face visibility, camera centering/distance, and upright posture.
  - Lightweight 2s frame sampling provides optional visual engagement feedback without blocking audio-only sessions.
- **Persistent MongoDB History & JWT Authentication:**
  - Secure `bcryptjs` password hashing, JWT authentication, local Multer PDF handling, and historical performance dashboard (`server/`).

---

## System Architecture

```text
React 19 + Vite Frontend (:5173)
  ├── REST (Axios) ─────────> Express + Mongoose Gateway (:5000) ──> Local MongoDB (:27017)
  │                             (/api/auth, /api/resumes, /api/interviews)
  └── REST + WebSocket ─────> FastAPI AI Microservice (:8000)
                                ├── /ai/analyze-resume  (PyMuPDF + MiniLM CPU)
                                ├── /ai/check-readiness (OpenCV + MediaPipe)
                                └── /ws/interview/{id}  (Whisper -> State Engine -> Ollama -> Piper)
```

---

## Prerequisites & Local Setup

1. **System Requirements:** Python 3.11+, Node.js 20+, FFmpeg, **Local MongoDB Community Server** (`127.0.0.1:27017`), and **[Ollama](https://ollama.com/)** with `qwen2.5:3b` pulled (`ollama pull qwen2.5:3b`).
2. **Environment Files:** Copy `.env.example` to `.env` in each service folder (`ai-service/.env`, `server/.env`, `client/.env`) and set matching strong `JWT_SECRET` values. (Never commit `.env` files.)
3. **AI Service (`ai-service/`):**
   ```powershell
   cd ai-service
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   .\.venv\Scripts\python.exe -m piper_tts.download_voices --download-dir models\voices en_US-lessac-medium
   .\.venv\Scripts\python.exe scripts\download_vision_model.py
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```
4. **Core Express API (`server/`):**
   ```powershell
   cd server
   npm install
   npm run dev
   ```
5. **React Frontend (`client/`):**
   ```powershell
   cd client
   npm install
   npm run dev
   ```

---

## Running Automated Tests

Run suites sequentially to avoid memory pressure on 16 GB laptops:

```powershell
# 1. Python AI Service unit & WebSocket tests
cd ai-service
.\.venv\Scripts\python.exe -m unittest discover -s tests -t . -v

# 2. Express API tests
cd ..\server
npm test

# 3. React lint & production build
cd ..\client
npm run lint
npm run build
```

---

## Upgrade Roadmap Status

- [x] **Baseline Full-Stack App:** Auth, Resume ATS Analyzer, Voice Studio, Vision Engagement, MongoDB History.
- [x] **Phase 1:** Git safety baseline, pinned `ai-service/requirements.txt`, atomic `PROCESSING_TURN` error recovery, and local Whisper `initial_prompt` benchmark (`ai-service/scripts/benchmark_whisper.py`).
- [x] **Phase 2:** `PAUSED` interview state, `pause_session`/`resume_session`, active duration timer, browser autoplay guard, live captions preview, and shared `useWebcamSampler` hook.
- [ ] **Phases 3–10:** 8-stage resume-aware state machine, 6-dimension Pydantic answer evaluation, Scikit-Learn `RandomForestClassifier` performance pipeline & validation, React report enhancements, and end-to-end tests.
