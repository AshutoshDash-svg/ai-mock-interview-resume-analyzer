import mongoose from 'mongoose'

const transcriptEntrySchema = new mongoose.Schema(
  {
    role: { type: String, enum: ['ai', 'user'], required: true },
    text: { type: String, required: true },
    difficulty: { type: String, default: '' },
    isFollowUp: { type: Boolean, default: false },
    wpm: { type: Number },
    totalFillers: { type: Number },
  },
  { _id: false },
)

const interviewSessionSchema = new mongoose.Schema(
  {
    userId: {
      type: mongoose.Schema.Types.ObjectId,
      ref: 'User',
      required: true,
      index: true,
    },
    resumeId: {
      type: mongoose.Schema.Types.ObjectId,
      ref: 'Resume',
      default: null,
    },
    sessionId: {
      type: String,
      required: true,
      trim: true,
    },
    jobRole: {
      type: String,
      required: true,
      trim: true,
    },
    mode: {
      type: String,
      enum: ['practice', 'real'],
      required: true,
    },
    finalDifficulty: {
      type: String,
      enum: ['easy', 'medium', 'hard'],
      default: 'medium',
    },
    totalTurns: { type: Number, default: 0 },
    coreQuestionsCovered: { type: Number, default: 0 },
    averageScores: {
      overall: { type: Number, default: 0 },
      technical_correctness: { type: Number, default: 0 },
      conceptual_understanding: { type: Number, default: 0 },
      relevance: { type: Number, default: 0 },
      completeness: { type: Number, default: 0 },
      communication_quality: { type: Number, default: 0 },
    },
    speechSummary: {
      spoken_turns: { type: Number, default: 0 },
      average_wpm: { type: Number, default: 0 },
      total_filler_words: { type: Number, default: 0 },
      filler_breakdown: { type: mongoose.Schema.Types.Mixed, default: {} },
      total_pauses: { type: Number, default: 0 },
      avg_speech_ratio_pct: { type: Number, default: 0 },
      avg_pitch_std_hz: { type: Number, default: 0 },
      clarity_summary: { type: String, default: '' },
    },
    visionSummary: {
      frames_analyzed: { type: Number, default: 0 },
      face_presence_pct: { type: Number, default: 0 },
      screen_attention_pct: { type: Number, default: 0 },
      posture_upright_pct: { type: Number, default: 0 },
      avg_head_turn_deg: { type: Number, default: 0 },
      engine_used: { type: String, default: 'none' },
    },
    hiringVerdict: {
      decision: { type: String, default: '' },
      overall_score: { type: Number, default: 0 },
      summary: { type: String, default: '' },
      decision_reasons: [{ type: String }],
      weak_areas: [{ type: String }],
      improvement_plan: [{ type: String }],
    },
    communicationAnalysis: {
      talking_style: { type: String, default: '' },
      tone_and_professionalism: { type: String, default: '' },
      clarity_and_structure: { type: String, default: '' },
      delivery_feedback: { type: String, default: '' },
      style_improvements: [{ type: String }],
    },
    questionReviews: [
      new mongoose.Schema(
        {
          turn_index: { type: Number },
          core_question_number: { type: Number },
          is_follow_up: { type: Boolean, default: false },
          difficulty: { type: String, default: '' },
          question_text: { type: String, default: '' },
          user_transcript: { type: String, default: '' },
          overall_score: { type: Number, default: 0 },
          scores: { type: mongoose.Schema.Types.Mixed, default: {} },
          incorrect_statements: [{ type: String }],
          missing_concepts: [{ type: String }],
          ideal_explanation: { type: String, default: '' },
        },
        { _id: false },
      ),
    ],
    mistakesToReview: [{ type: String }],
    missingConceptsToStudy: [{ type: String }],
    transcript: [transcriptEntrySchema],
  },
  {
    timestamps: true,
  },
)

export const InterviewSession = mongoose.model(
  'InterviewSession',
  interviewSessionSchema,
)
