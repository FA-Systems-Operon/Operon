// AI contribution: Below 50% AI-generated
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import { grantClientAccess, listUserClients, revokeClientAccess, type Client } from '../api'
import type { AuthUser } from '../auth'
import TopNav from '../components/TopNav'
import ClientAccessPage from './ClientAccessPage'

const ADMIN: AuthUser = { id: '00000000-0000-4000-8000-000000000001', email: 'ada@example.test', display_name: 'Ada Admin', role: 'admin' }
const RITA: AuthUser = { id: '00000000-0000-4000-8000-000000000002', email: 'rita@example.test', display_name: 'Rita Reviewer', role: 'reviewer' }

const PLATEAU: Client = { id: '00000000-0000-4000-8000-0000000000c1', name: 'Plateau Basements', created_at: '2026-11-01T00:00:00Z' }
const ACME: Client = { id: '00000000-0000-4000-8000-0000000000c2', name: 'acme plumbing', created_at: '2026-11-02T00:00:00Z' }
const RITA_URL = `/api/v1/users/${RITA.id}/clients`

function reply(status: number, body?: unknown) {
  return Promise.resolve({
    ok: status < 400,
    status,
    json: () => Promise.resolve(body),
  } as Response)
}

// A small fake of the #148 API: it keeps Rita's assignments so a change shows up on
// the next read, the way the real list refreshes.
function fakeApi(options: { assigned?: Client[]; failWrites?: number } = {}) {
  let assigned = [...(options.assigned ?? [])]
  const fetchMock = vi.fn((url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    if (url === '/api/v1/users') return reply(200, [ADMIN, RITA])
    if (url === '/api/v1/clients') return reply(200, [PLATEAU, ACME])
    if (url === `${RITA_URL}`) return reply(200, assigned)
    const write = url.startsWith(`${RITA_URL}/`) ? [url, url.slice(RITA_URL.length + 1)] : null
    if (write && (method === 'PUT' || method === 'DELETE')) {
      if (options.failWrites) return reply(options.failWrites, { detail: 'nope' })
      const client = [PLATEAU, ACME].find((candidate) => candidate.id === write[1])!
      assigned =
        method === 'PUT'
          ? [...assigned.filter((c) => c.id !== client.id), client]
          : assigned.filter((c) => c.id !== client.id)
      return reply(method === 'PUT' ? 200 : 204, method === 'PUT' ? {} : undefined)
    }
    return reply(404, { detail: 'Not found' })
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function calls(fetchMock: ReturnType<typeof fakeApi>, method: string, url: string) {
  return fetchMock.mock.calls.filter(
    ([calledUrl, init]) => calledUrl === url && (init?.method ?? 'GET') === method,
  )
}

async function chooseRita() {
  const user = userEvent.setup()
  await user.selectOptions(
    await screen.findByRole('combobox', { name: 'User' }),
    'Rita Reviewer (rita@example.test), reviewer',
  )
  return user
}

afterEach(() => {
  vi.unstubAllGlobals()
})

test('a non-admin is told the page is for admins and nothing is fetched', () => {
  const fetchMock = fakeApi()
  render(<ClientAccessPage user={RITA} />)

  expect(screen.getByRole('alert')).toHaveTextContent('Only admins can manage client access.')
  expect(screen.queryByRole('combobox')).not.toBeInTheDocument()
  expect(fetchMock).not.toHaveBeenCalled()
})

test("lists a chosen user's clients", async () => {
  fakeApi({ assigned: [PLATEAU] })
  render(<ClientAccessPage user={ADMIN} />)
  await chooseRita()

  const list = await screen.findByRole('list', { name: 'Clients Rita Reviewer can access' })
  expect(within(list).getAllByRole('listitem').map((row) => row.firstChild?.textContent)).toEqual([
    'Plateau Basements',
  ])
  // Only clients Rita doesn't have yet are offered.
  const grant = screen.getByRole('combobox', { name: 'Give access to another client' })
  expect(within(grant).getAllByRole('option').map((option) => option.textContent)).toEqual([
    'Choose a client',
    'acme plumbing',
  ])
})

test('says so when the user has no clients', async () => {
  fakeApi()
  render(<ClientAccessPage user={ADMIN} />)
  await chooseRita()

  expect(await screen.findByText('No clients yet.')).toBeInTheDocument()
})

test('granting asks first, then calls the #148 endpoint and refreshes the list', async () => {
  const fetchMock = fakeApi()
  document.cookie = 'operon_csrf=token-123'
  render(<ClientAccessPage user={ADMIN} />)
  const user = await chooseRita()
  await screen.findByText('No clients yet.')

  await user.selectOptions(screen.getByRole('combobox', { name: 'Give access to another client' }), 'acme plumbing')
  await user.click(screen.getByRole('button', { name: 'Grant access' }))

  // Nothing is saved until the admin confirms.
  expect(calls(fetchMock, 'PUT', `${RITA_URL}/${ACME.id}`)).toHaveLength(0)
  expect(screen.getByRole('group', { name: 'Confirm change' })).toHaveTextContent(
    'Give Rita Reviewer access to acme plumbing?',
  )

  await user.click(screen.getByRole('button', { name: 'Confirm grant' }))

  const list = await screen.findByRole('list', { name: 'Clients Rita Reviewer can access' })
  expect(within(list).getByText('acme plumbing')).toBeInTheDocument()
  const [[, init]] = calls(fetchMock, 'PUT', `${RITA_URL}/${ACME.id}`)
  expect(init).toMatchObject({ method: 'PUT', credentials: 'include' })
  expect((init?.headers as Record<string, string>)['X-CSRF-Token']).toBe('token-123')
  // Read once on choosing Rita, and again after the grant.
  expect(calls(fetchMock, 'GET', `${RITA_URL}`)).toHaveLength(2)
  expect(screen.getByText('Rita Reviewer can now access acme plumbing.')).toBeInTheDocument()
  expect(screen.queryByRole('group', { name: 'Confirm change' })).not.toBeInTheDocument()
})

test('revoking asks first, then calls the #148 endpoint and refreshes the list', async () => {
  const fetchMock = fakeApi({ assigned: [PLATEAU] })
  render(<ClientAccessPage user={ADMIN} />)
  const user = await chooseRita()

  await user.click(await screen.findByRole('button', { name: 'Revoke access to Plateau Basements' }))
  expect(screen.getByRole('group', { name: 'Confirm change' })).toHaveTextContent(
    "Remove Rita Reviewer's access to Plateau Basements? They will no longer see this client.",
  )
  expect(calls(fetchMock, 'DELETE', `${RITA_URL}/${PLATEAU.id}`)).toHaveLength(0)

  await user.click(screen.getByRole('button', { name: 'Confirm revoke' }))

  expect(await screen.findByText('No clients yet.')).toBeInTheDocument()
  expect(calls(fetchMock, 'DELETE', `${RITA_URL}/${PLATEAU.id}`)).toHaveLength(1)
  expect(screen.getByText('Rita Reviewer can no longer access Plateau Basements.')).toBeInTheDocument()
})

test('cancel leaves access unchanged', async () => {
  const fetchMock = fakeApi({ assigned: [PLATEAU] })
  render(<ClientAccessPage user={ADMIN} />)
  const user = await chooseRita()

  await user.click(await screen.findByRole('button', { name: 'Revoke access to Plateau Basements' }))
  await user.click(screen.getByRole('button', { name: 'Cancel' }))

  expect(screen.queryByRole('group', { name: 'Confirm change' })).not.toBeInTheDocument()
  expect(calls(fetchMock, 'DELETE', `${RITA_URL}/${PLATEAU.id}`)).toHaveLength(0)
  expect(screen.getByText('Plateau Basements')).toBeInTheDocument()
})

test('a refused change is explained and the list stays as it was', async () => {
  fakeApi({ assigned: [PLATEAU], failWrites: 403 })
  render(<ClientAccessPage user={ADMIN} />)
  const user = await chooseRita()

  await user.click(await screen.findByRole('button', { name: 'Revoke access to Plateau Basements' }))
  await user.click(screen.getByRole('button', { name: 'Confirm revoke' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('Only admins can manage client access.')
  expect(screen.getByText('Plateau Basements', { selector: '.access-name' })).toBeInTheDocument()
})

test('a change to a user or client that is gone says to reload', async () => {
  fakeApi({ assigned: [PLATEAU], failWrites: 404 })
  render(<ClientAccessPage user={ADMIN} />)
  const user = await chooseRita()

  await user.click(await screen.findByRole('button', { name: 'Revoke access to Plateau Basements' }))
  await user.click(screen.getByRole('button', { name: 'Confirm revoke' }))

  expect(await screen.findByRole('alert')).toHaveTextContent(
    'That user or client no longer exists. Reload the page to see the current list.',
  )
})

test('an admin user is shown as having every client, with nothing to grant or revoke', async () => {
  const fetchMock = fakeApi()
  render(<ClientAccessPage user={ADMIN} />)
  const user = userEvent.setup()
  await user.selectOptions(
    await screen.findByRole('combobox', { name: 'User' }),
    'Ada Admin (ada@example.test), admin',
  )

  expect(screen.getByText(/Admins have access to all clients/)).toHaveTextContent(
    'Admins have access to all clients, so there is nothing to grant or revoke for Ada Admin.',
  )
  expect(screen.queryByRole('button', { name: /Revoke|Grant access/ })).not.toBeInTheDocument()
  expect(calls(fetchMock, 'GET', `/api/v1/users/${ADMIN.id}/clients`)).toHaveLength(0)
})

// SonarCloud S8476: an ID from the page must never turn into another path.
test.each([
  ['a user ID', () => listUserClients('..')],
  ['a client ID on grant', () => grantClientAccess(RITA.id, '../../clients')],
  ['a client ID on revoke', () => revokeClientAccess(RITA.id, 'c1?x=1')],
])('refuses %s that is not a UUID without calling the API', async (_name, call) => {
  const fetchMock = fakeApi()
  await expect(call()).rejects.toThrow('Not a valid ID.')
  expect(fetchMock).not.toHaveBeenCalled()
})

test('says so when users and clients cannot be loaded', async () => {
  vi.stubGlobal('fetch', vi.fn(() => reply(500, {})))
  render(<ClientAccessPage user={ADMIN} />)

  expect(await screen.findByRole('alert')).toHaveTextContent("Couldn't load users and clients.")
})

test('only admins get the Client access link in the menu', () => {
  vi.stubGlobal('fetch', vi.fn(() => reply(200, [])))
  const nav = (isAdmin: boolean) => (
    <TopNav active={null} path="/" onLogout={async () => {}} isLoggingOut={false} isAdmin={isAdmin} canReview={isAdmin} />
  )

  const { rerender } = render(nav(false))
  expect(screen.queryByRole('link', { name: 'Client access' })).not.toBeInTheDocument()

  rerender(nav(true))
  expect(screen.getByRole('link', { name: 'Client access' })).toHaveAttribute('href', '#/access')
})
