import mongoose from 'mongoose'

const resumeSchema = new mongoose.Schema(
  {
    userId: {
      type: mongoose.Schema.Types.ObjectId,
      ref: 'User',
      required: true,
      index: true,
    },
    originalFileName: {
      type: String,
      required: true,
      trim: true,
    },
    storedFilePath: {
      type: String,
      required: true,
    },
    jobRole: {
      type: String,
      required: true,
      trim: true,
    },
    jobDescription: {
      type: String,
      default: '',
    },
    overallScore: {
      type: Number,
      required: true,
      min: 0,
      max: 100,
    },
    breakdown: {
      skillMatchScore: { type: Number, default: 0 },
      semanticSimilarityScore: { type: Number, default: 0 },
      completenessScore: { type: Number, default: 0 },
      cosineSimilarityRaw: { type: Number, default: 0 },
    },
    parsedData: {
      contact: {
        email: { type: String, default: '' },
        phone: { type: String, default: '' },
        hasLinkedIn: { type: Boolean, default: false },
        hasGitHub: { type: Boolean, default: false },
      },
      skills: [{ type: String }],
      education: [{ type: String }],
      projects: [{ type: String }],
      experience: [{ type: String }],
      quantifiableMetricsCount: { type: Number, default: 0 },
    },
    targetSkills: [{ type: String }],
    matchedSkills: [{ type: String }],
    missingSkills: [{ type: String }],
    suggestions: [{ type: String }],
    interviewResumeSummary: {
      type: String,
      default: '',
    },
  },
  {
    timestamps: true,
  },
)

export const Resume = mongoose.model('Resume', resumeSchema)
