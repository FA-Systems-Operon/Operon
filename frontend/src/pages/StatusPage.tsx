// AI contribution: 50% or more
import { useEffect, useState } from 'react'

type OllamaStatus = {
  status?: string
  url?: string
  models?: string[]
  configured_model?: string | null
  model_installed?: boolean
}

type ApiStatus = {
  api?: string
  db?: string
  ollama?: OllamaStatus
}

// Developer check that the API, database and Ollama are reachable (/#/status).
export default function StatusPage() {
  const [status, setStatus] = useState<ApiStatus | string>('checking...')
  const [reply, setReply] = useState('')
  const [denied, setDenied] = useState(false)

  useEffect(() => {
    fetch('/api/v1/status')
      .then((response) => {
        // The API only answers admins (#247).
        if (response.status === 403) setDenied(true)
        return response.json()
      })
      .then(setStatus)
      .catch(() => setStatus('API unreachable'))
  }, [])

  async function testModel() {
    setReply('Waiting for the model...')
    try {
      const response = await fetch('/api/v1/ollama/test')
      const data = await response.json()
      if (response.ok) {
        setReply(`${data.model}: ${data.response}`)
      } else {
        setReply(data.detail ?? 'Request failed')
      }
    } catch {
      setReply('API unreachable')
    }
  }

  if (denied) {
    return (
      <section className="status-page">
        <h1>Status</h1>
        <p role="alert">Only admins can see the system status.</p>
      </section>
    )
  }

  const ollama = typeof status === 'object' ? status.ollama : undefined

  return (
    <section className="status-page">
      <h1>Status</h1>
      {typeof status === 'string' ? (
        <p>{status}</p>
      ) : (
        <section>
          <p>
            <strong>Configured model:</strong>{' '}
            {ollama?.configured_model ?? 'not set (add OLLAMA_MODEL to .env)'}
          </p>
          <p>
            <strong>Ollama URL:</strong> {ollama?.url ?? 'unknown'}
          </p>
          <p>
            <strong>Reachable from API:</strong> {ollama?.status ?? 'unknown'}
          </p>
          <p>
            <strong>Installed on host:</strong>{' '}
            {ollama?.models?.length ? ollama.models.join(', ') : 'none reported'}
          </p>
        </section>
      )}
      <button className="button" onClick={testModel}>
        Test the model via the API
      </button>
      <p>{reply}</p>
      <pre>{JSON.stringify(status, null, 2)}</pre>
    </section>
  )
}
