// AI contribution: Below 50% AI-generated

import { useEffect, useState } from 'react'
import {
  ApiError,
  grantClientAccess,
  listAccessUsers,
  listClients,
  listUserClients,
  revokeClientAccess,
  type Client,
} from '../api'
import type { AuthUser } from '../auth'
import { initials } from './AddSourcesPage'

type ClientAccessPageProps = {
  user: AuthUser | null
}

// A change waiting for the admin to confirm it.
type Pending = { kind: 'grant' | 'revoke'; client: Client }

const ONLY_ADMINS = 'Only admins can manage client access.'

function errorText(caught: unknown, fallback: string): string {
  if (caught instanceof ApiError && caught.status === 403) return ONLY_ADMINS
  if (caught instanceof ApiError && caught.status === 404) {
    return 'That user or client no longer exists. Reload the page to see the current list.'
  }
  return fallback
}

// Admin page (#227): choose a user, see the clients they can access, and grant or
// revoke one at a time. Every change is confirmed first and recorded in the audit log.
export default function ClientAccessPage({ user }: ClientAccessPageProps) {
  const isAdmin = user?.role === 'admin'
  const [users, setUsers] = useState<AuthUser[] | null>(null)
  const [clients, setClients] = useState<Client[] | null>(null)
  const [loadError, setLoadError] = useState('')

  const [userId, setUserId] = useState('')
  // The chosen user's clients. Null while they load.
  const [assigned, setAssigned] = useState<Client[] | null>(null)
  // Bumped after each saved change so the list is fetched again from the API.
  const [refreshes, setRefreshes] = useState(0)
  const [assignedError, setAssignedError] = useState('')

  const [toGrant, setToGrant] = useState('')
  const [pending, setPending] = useState<Pending | null>(null)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState('')
  const [saved, setSaved] = useState('')

  useEffect(() => {
    if (!isAdmin) return
    let active = true
    Promise.all([listAccessUsers(), listClients()])
      .then(([userList, clientList]) => {
        if (!active) return
        setUsers(userList)
        setClients(clientList)
      })
      .catch((caught: unknown) => {
        if (active) setLoadError(errorText(caught, "Couldn't load users and clients."))
      })
    return () => {
      active = false
    }
  }, [isAdmin])

  // Admins can see every client whatever is assigned (#148), so their list isn't asked for.
  const chosenIsAdmin = users?.find((candidate) => candidate.id === userId)?.role === 'admin'

  useEffect(() => {
    if (!userId || chosenIsAdmin) return
    // Ignore a reply for a user who is no longer chosen.
    let active = true
    listUserClients(userId)
      .then((list) => {
        if (active) setAssigned(list)
      })
      .catch((caught: unknown) => {
        if (active) setAssignedError(errorText(caught, "Couldn't load this user's clients."))
      })
    return () => {
      active = false
    }
  }, [userId, chosenIsAdmin, refreshes])

  // The backend enforces this too; the page just doesn't ask for the data.
  if (!isAdmin) {
    return (
      <section className="client-access">
        <p role="alert">{ONLY_ADMINS}</p>
      </section>
    )
  }

  const chosen = users?.find((candidate) => candidate.id === userId) ?? null
  const assignedIds = new Set(assigned?.map((client) => client.id))
  const grantable = clients?.filter((client) => !assignedIds.has(client.id)) ?? []

  function chooseUser(id: string) {
    setUserId(id)
    setAssigned(null)
    setAssignedError('')
    setToGrant('')
    setPending(null)
    setSaveError('')
    setSaved('')
  }

  function ask(kind: Pending['kind'], client: Client) {
    setPending({ kind, client })
    setSaveError('')
    setSaved('')
  }

  async function confirm() {
    if (!pending || !chosen || saving) return
    const { kind, client } = pending
    setSaving(true)
    setSaveError('')
    try {
      if (kind === 'grant') await grantClientAccess(chosen.id, client.id)
      else await revokeClientAccess(chosen.id, client.id)
      setSaved(
        kind === 'grant'
          ? `${chosen.display_name} can now access ${client.name}.`
          : `${chosen.display_name} can no longer access ${client.name}.`,
      )
      setPending(null)
      setToGrant('')
      setRefreshes((count) => count + 1)
    } catch (caught) {
      setSaveError(errorText(caught, "Couldn't save the change. Try again."))
    } finally {
      setSaving(false)
    }
  }

  const loading = users === null && !loadError

  return (
    <section className="client-access">
      <h1>Client access</h1>
      <p className="lead">
        Choose who can see and work on each client. Every grant and revoke is recorded in the{' '}
        <a href="#/audit">audit log</a>.
      </p>

      {loading && (
        <p className="field-note" role="status">
          Loading users and clients…
        </p>
      )}
      {loadError && <p role="alert" className="field-error">{loadError}</p>}

      {users !== null && (
        <>
          <label className="field-label" htmlFor="access-user">
            User
          </label>
          <div className="picker">
            <span className="avatar" aria-hidden="true">
              {chosen ? initials(chosen.display_name) : '?'}
            </span>
            <select
              id="access-user"
              value={userId}
              disabled={saving}
              onChange={(event) => chooseUser(event.target.value)}
            >
              <option value="" disabled>
                {users.length ? 'Choose a user' : 'No users yet'}
              </option>
              {users.map((candidate) => (
                <option key={candidate.id} value={candidate.id}>
                  {candidate.display_name} ({candidate.email}), {candidate.role}
                </option>
              ))}
            </select>
            <svg className="chevron" viewBox="0 0 16 16" aria-hidden="true">
              <path d="M4 6l4 4 4-4" />
            </svg>
          </div>
        </>
      )}

      {chosen && chosenIsAdmin && (
        <div className="access-panel">
          <p className="field-note" role="status">
            Admins have access to all clients, so there is nothing to grant or revoke for{' '}
            {chosen.display_name}.
          </p>
        </div>
      )}

      {chosen && !chosenIsAdmin && (
        <div className="access-panel">
          <h2>Clients {chosen.display_name} can access</h2>

          {assigned === null && !assignedError && (
            <p className="field-note" role="status">
              Loading clients…
            </p>
          )}
          {assignedError && <p role="alert" className="field-error">{assignedError}</p>}

          {assigned !== null && assigned.length === 0 && (
            <p className="field-note">No clients yet.</p>
          )}

          {assigned !== null && assigned.length > 0 && (
            <ul className="review-card access-list" aria-label={`Clients ${chosen.display_name} can access`}>
              {assigned.map((client) => (
                <li key={client.id} className="access-row">
                  <span className="access-name">{client.name}</span>
                  <button
                    type="button"
                    className="button"
                    disabled={saving}
                    onClick={() => ask('revoke', client)}
                    aria-label={`Revoke access to ${client.name}`}
                  >
                    Revoke
                  </button>
                </li>
              ))}
            </ul>
          )}

          {assigned !== null && (
            <div className="access-grant">
              <label className="field-label" htmlFor="access-client">
                Give access to another client
              </label>
              <div className="access-grant-row">
                <div className="picker">
                  <select
                    id="access-client"
                    value={toGrant}
                    disabled={saving || grantable.length === 0}
                    onChange={(event) => setToGrant(event.target.value)}
                  >
                    <option value="" disabled>
                      {grantable.length ? 'Choose a client' : 'Has access to every client'}
                    </option>
                    {grantable.map((client) => (
                      <option key={client.id} value={client.id}>
                        {client.name}
                      </option>
                    ))}
                  </select>
                  <svg className="chevron" viewBox="0 0 16 16" aria-hidden="true">
                    <path d="M4 6l4 4 4-4" />
                  </svg>
                </div>
                <button
                  type="button"
                  className="button button-primary"
                  disabled={saving || !toGrant}
                  onClick={() => {
                    const client = grantable.find((candidate) => candidate.id === toGrant)
                    if (client) ask('grant', client)
                  }}
                >
                  Grant access
                </button>
              </div>
            </div>
          )}

          {pending && (
            <div className="access-confirm" role="group" aria-label="Confirm change">
              <p>
                {pending.kind === 'grant'
                  ? `Give ${chosen.display_name} access to ${pending.client.name}?`
                  : `Remove ${chosen.display_name}'s access to ${pending.client.name}? They will no longer see this client.`}
              </p>
              <div className="access-confirm-actions">
                <button
                  type="button"
                  className="button button-primary"
                  disabled={saving}
                  onClick={() => void confirm()}
                >
                  {saving ? 'Saving…' : pending.kind === 'grant' ? 'Confirm grant' : 'Confirm revoke'}
                </button>
                <button
                  type="button"
                  className="button"
                  disabled={saving}
                  onClick={() => setPending(null)}
                >
                  Cancel
                </button>
              </div>
            </div>
          )}

          {saveError && <p role="alert" className="field-error">{saveError}</p>}
          <p role="status" className="field-note">
            {saved}
          </p>
        </div>
      )}
    </section>
  )
}
