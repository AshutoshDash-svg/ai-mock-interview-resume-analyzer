import mongoose from 'mongoose'

const DEFAULT_LOCAL_URI = 'mongodb://127.0.0.1:27017/ai_mock_interview'

export async function connectDatabase(uri = process.env.MONGODB_URI || DEFAULT_LOCAL_URI) {
  try {
    const conn = await mongoose.connect(uri)
    console.log(
      `[MongoDB] Connected locally -> host: ${conn.connection.host} | db: ${conn.connection.name}`,
    )
    return conn
  } catch (error) {
    console.error('[MongoDB] Connection failed:', error.message)
    console.error(
      `[MongoDB] Check that local MongoDB Community Server is running at ${uri}`,
    )
    throw error
  }
}
