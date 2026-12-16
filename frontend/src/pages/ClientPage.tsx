// AI contribution: 50% or more
import { useEffect, useState } from 'react'
import {
  getClient,
  listClientDocuments,
  ApiError,
  type Client,
  type SourceDocument,
} from '../api'
import { addSourcesHref } from '../router'
import ClientProfileVersions from '../components/ClientProfileVersions'


type ClientPageProps = {
  clientId: string | null
  canStartIntake?: boolean
}

type ClientDetails = {
  client: Client
  documents: SourceDocument[]
}

export default function ClientPage({
  clientId,
  canStartIntake = false,
}: ClientPageProps) {
  const [details, setDetails] =
    useState<ClientDetails | null>(null)

  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    if (!clientId) return

    let active = true

    Promise.all([
      getClient(clientId),
      listClientDocuments(clientId),
    ])
      .then(([client, documents]) => {
        if (active) {
          setDetails({ client, documents })
        }
      })
      .catch((error: unknown) => {
        if (!active) return

        if (error instanceof ApiError && error.status === 404) {
          setError('Client not found.')
        } else {
          setError("Couldn't load client information.")
        }
      })

    return () => {
      active = false
    }
  }, [clientId, attempt])

  function retry() {
    setError('')
    setDetails(null)
    setAttempt((previous) => previous + 1)
  }

  return (
    <section className="brain-page">
      <a className="brain-back-link" href="#/brain">
        ← Back to clients
      </a>

      <p className="brain-eyebrow">
        BRAIN / CLIENT KNOWLEDGE
      </p>

      {!clientId ? (
        <p className="field-error" role="alert">
          No client selected.
        </p>
      ) : error ? (
        <div className="review-error">
          <p className="field-error" role="alert">
            {error}
          </p>

          <button
            className="button"
            type="button"
            onClick={retry}
          >
            Try again
          </button>
        </div>
      ) : details === null ||
        details.client.id !== clientId ? (
        <p className="field-note" role="status">
          Loading client information…
        </p>
      ) : (
        <>
          <header className="brain-client-header">
            <div>
              <h1>{details.client.name}</h1>

              <p className="lead">
                Client knowledge, sources and profile versions.
              </p>
            </div>

            {canStartIntake && (
              <a
                className="button button-primary"
                href={addSourcesHref(clientId)}
              >
                + Add sources
              </a>
            )}
          </header>

          <div className="brain-detail-grid">
            <section className="brain-panel">
             <h2>Profile versions</h2>

                <ClientProfileVersions
                 key={clientId}
              clientId={clientId}
               />
            </section>

            <section className="brain-panel">
              <h2>
                Sources · {details.documents.length}
              </h2>

              {details.documents.length === 0 ? (
                <p className="field-note">
                  No source documents available.
                </p>
              ) : (
                <ul className="brain-source-list">
                  {details.documents.map((document) => (
                    <li
                      key={document.id}
                      className="brain-source-item"
                    >
                      <strong>
                        {document.original_filename}
                      </strong>

                      <p className="field-note">
                        {document.kind === 'transcript'
                          ? 'Call transcript with the client'
                          : document.kind === 'intake'
                            ? 'Intake'
                            : 'Document'}
                        {' · '}
                        <time dateTime={document.uploaded_at}>
                          {new Date(
                            document.uploaded_at,
                          ).toLocaleDateString()}
                        </time>
                      </p>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        </>
      )}
    </section>
  )
}