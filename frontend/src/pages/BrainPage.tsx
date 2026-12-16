// AI contribution: 50% or more
import { useEffect, useState } from 'react'
import { listClients, type Client } from '../api'
import { brainClientHref } from '../router'


export default function BrainPage() {
  const [clients, setClients] = useState<Client[] | null>(null)
  const [loadFailed, setLoadFailed] = useState(false)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let active = true

    listClients()
      .then((list) => {
        if (active) setClients(list)
      })
      .catch(() => {
        if (active) setLoadFailed(true)
      })

    return () => {
      active = false
    }
  }, [attempt])

  function retry() {
    setLoadFailed(false)
    setClients(null)
    setAttempt((previous) => previous + 1)
  }

  let content

  if (loadFailed) {
    content = (
      <div className="review-error">
        <p className="field-error" role="alert">
          Couldn't load clients.
        </p>

        <button
          className="button"
          type="button"
          onClick={retry}
        >
          Try again
        </button>
      </div>
    )
  } else if (clients === null) {
    content = (
      <p className="field-note" role="status">
        Loading clients…
      </p>
    )
  } else if (clients.length === 0) {
    content = (
      <p className="field-note">
        No clients available.
      </p>
    )
  } else {
    content = (
      <div className="brain-client-list">
        {clients.map((client) => (
          <a
            key={client.id}
            className="brain-client-card"
            href={brainClientHref(client.id)}
          >
            <div>
              <h2>{client.name}</h2>
              <p className="field-note">
                View client knowledge, sources and versions.
              </p>
            </div>

            <span>Open client →</span>
          </a>
        ))}
      </div>
    )
  }

  return (
    <section className="brain-page">
      <p className="brain-eyebrow">
        BRAIN / CLIENT KNOWLEDGE
      </p>

      <h1>Clients</h1>

      <p className="lead">
        Browse client knowledge, source documents
        and profile versions.
      </p>

      {content}
    </section>
  )
}