import mongoose from 'mongoose'

const userSchema = new mongoose.Schema(
  {
    name: {
      type: String,
      required: [true, 'Name is required'],
      trim: true,
      minlength: [2, 'Name must be at least 2 characters'],
      maxlength: [80, 'Name cannot exceed 80 characters'],
    },
    email: {
      type: String,
      required: [true, 'Email is required'],
      unique: true,
      lowercase: true,
      trim: true,
      match: [/^\S+@\S+\.\S+$/, 'Please provide a valid email address'],
    },
    passwordHash: {
      type: String,
      required: true,
      // Exclude password hash from normal queries unless explicitly requested
      select: false,
    },
    targetRole: {
      type: String,
      trim: true,
      default: 'Software Engineer',
    },
  },
  {
    timestamps: true,
  },
)

export const User = mongoose.model('User', userSchema)
