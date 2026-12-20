import path from 'path'
import { fileURLToPath } from 'url'
import dotenv from 'dotenv'
import { createApp } from './app.js'
import { connectDatabase } from './config/db.js'

const __filename = fileURLToPath(import.meta.url)
const __dirname = path.dirname(__filename)

dotenv.config({ path: path.resolve(__dirname, '../.env') })

const PORT = Number(process.env.PORT) || 5000

async function startServer() {
  await connectDatabase()
  const app = createApp()
  app.listen(PORT, '127.0.0.1', () => {
    console.log(`[Express] Core API running on http://127.0.0.1:${PORT}`)
  })
}

startServer().catch(() => {
  process.exit(1)
})
