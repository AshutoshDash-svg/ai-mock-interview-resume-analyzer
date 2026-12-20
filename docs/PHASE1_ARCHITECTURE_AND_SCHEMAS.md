# Phase 1: Architecture, Local MongoDB Schemas & WebSocket Protocol

## 1. Local Database Configuration

- **Database Engine:** Local MongoDB Community Server
- **Connection URI:** `mongodb://127.0.0.1:27017/ai_mock_interview`
- **Database Name:** `ai_mock_interview`

Configured in both `server/.env` and `ai-service/.env` so both services share one local source of truth without any cloud dependency.

---

## 2. MongoDB Collections (Schemas Planned for Express + FastAPI)

### A. `users`
- `_id`: ObjectId
- `name`: String (required)
- `email`: String (required, unique, lowercase)
- `passwordHash`: String (bcryptjs hash, required)
- `targetRole`: String (optional default role, e.g., `"Software Engineer"`)
- `createdAt`, `updatedAt`: Date

### B. `resumes`
- `_id`: ObjectId
- `userId`: ObjectId (ref `users`)
- `originalFileName`: String
- `filePath`: String (local path in `server/uploads/`)
- `rawText`: String
- `parsedData`:
  - `skills`: `[String]`
  - `education`: `[{ degree, institution, year }]`
  - `projects`: `[{ title, techStack, description }]`
  - `experience`: `[{ role, company, duration, highlights }]`
- `atsAnalysis`:
  - `jobRole`: String
  - `jobDescription`: String
  - `overallScore`: Number (0–100)
  - `breakdown`:
    - `skillMatchScore`: Number (0–40)
    - `semanticSimilarityScore`: Number (0–35)
    - `completenessScore`: Number (0–25)
  - `matchedSkills`: `[String]`
  - `missingSkills`: `[String]`
  - `suggestions`: `[String]`
- `createdAt`: Date

### C. `interviewsessions`
- `_id`: ObjectId
- `userId`: ObjectId (ref `users`)
- `resumeId`: ObjectId (ref `resumes`, optional)
- `jobRole`: String (e.g., `"Backend Developer"`)
- `mode`: Enum (`"practice"` | `"real"`)
- `initialDifficulty`: Enum (`"easy"` | `"medium"` | `"hard"`)
- `currentDifficulty`: Enum (`"easy"` | `"medium"` | `"hard"`)
- `currentState`: Enum (`"IDLE"` | `"AI_ASKING"` | `"WAITING_FOR_USER"` | `"USER_SPEAKING"` | `"PROCESSING_TURN"` | `"COMPLETED"`)
- `maxCoreQuestions`: Number (default `5`)
- `turns`: Array of Turn objects:
  - `turnIndex`: Number
  - `isFollowUp`: Boolean
  - `difficulty`: String
  - `questionText`: String
  - `userTranscript`: String
  - `evaluation`:
    - `technicalCorrectness`: Number (0–10)
    - `conceptualUnderstanding`: Number (0–10)
    - `relevance`: Number (0–10)
    - `completeness`: Number (0–10)
    - `communicationQuality`: Number (0–10)
    - `overallScore`: Number (0–10, deterministic weighted average)
    - `incorrectStatements`: `[String]`
    - `missingConcepts`: `[String]`
    - `idealExplanation`: String
  - `audioMetrics`: `{ wpm, pauseCount, avgPauseSec, fillerCount, fillerWords }`
  - `visionMetrics`: `{ facePresencePct, screenAttentionPct }`
  - `aiSpokenReply`: String
  - `nextAction`: Enum (`"FOLLOW_UP"` | `"NEXT_TOPIC"` | `"END_INTERVIEW"`)
  - `createdAt`: Date
- `startedAt`, `endedAt`: Date

### D. `finalreports`
- `_id`: ObjectId
- `sessionId`: ObjectId (ref `interviewsessions`, unique)
- `userId`: ObjectId (ref `users`)
- `mode`: String
- `jobRole`: String
- `averageScores`:
  - `overall`: Number
  - `technicalCorrectness`: Number
  - `conceptualUnderstanding`: Number
  - `relevance`: Number
  - `completeness`: Number
  - `communicationQuality`: Number
- `speechSummary`: `{ avgWpm, totalFillers, totalPauses }`
- `visionSummary`: `{ avgFacePresencePct, avgScreenAttentionPct }`
- `strengths`: `[String]`
- `mistakesToReview`: `[String]`
- `missingConceptsToStudy`: `[String]`
- `improvementPlan`: `[String]`
- `createdAt`: Date

---

## 3. Real-Time WebSocket Message Protocol (`ws://127.0.0.1:8000/ws/interview/{session_id}`)

### Client (React) -> Server (FastAPI)
- `{"type": "start_session", "mode": "practice", "job_role": "Backend Developer", "difficulty": "medium"}`
- `{"type": "tts_playback_finished"}` (tells server AI finished speaking -> server moves to `WAITING_FOR_USER`)
- `{"type": "user_started_speaking"}`
- Binary WebSocket frames (audio `.webm` / `.wav` bytes) + `{"type": "submit_audio", "format": "webm"}`
- `{"type": "video_frame", "image_base64": "..."}` (sampled every 1.5–2s)
- `{"type": "end_session"}`

### Server (FastAPI) -> Client (React)
- `{"type": "state_change", "state": "AI_ASKING" | "WAITING_FOR_USER" | "PROCESSING_TURN" | "COMPLETED"}`
- `{"type": "ai_turn", "text": "...", "is_follow_up": false, "difficulty": "medium", "audio_base64": "..."}`
- `{"type": "transcript", "text": "...", "wpm": 124, "fillers": ["like"]}`
- `{"type": "turn_feedback", "mode": "practice", "evaluation": {...}}` (only reveals corrections immediately in `practice` mode)
- `{"type": "final_report", "report": {...}}`
- `{"type": "error", "message": "..."}`
