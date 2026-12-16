// AI contribution: 50% or more
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import App from '../App'
import type { ProfileVersion } from '../api'
import type { Role } from '../auth'

const USER = {
  id: 'u1',
  email: 'reviewer@example.com',
  display_name: 'Test User',
  role: 'reviewer',
}

const CLIENTS = [
  {
    id: 'c1',
    name: 'Atelier Reno',
    created_at: '2026-11-10T10:00:00Z',
  },
  {
    id: 'c2',
    name: 'Hudson Decks',
    created_at: '2026-11-12T10:00:00Z',
  },
]

const DOCUMENTS = [
  {
    id: 'd1',
    client_id: 'c1',
    original_filename: 'atelier-intake.txt',
    content_type: 'text/plain',
    size_bytes: 1024,
    sha256: 'hash1',
    kind: 'intake',
    uploaded_at: '2026-11-13T10:00:00Z',
  },
  {
    id: 'd2',
    client_id: 'c2',
    original_filename: 'hudson-intake.txt',
    content_type: 'text/plain',
    size_bytes: 1024,
    sha256: 'hash2',
    kind: 'intake',
    uploaded_at: '2026-11-14T10:00:00Z',
  },
  
]

const VERSIONS: Record<string, ProfileVersion[]> = {
  c1: [
    {
      id: 'v1',
      client_profile_id: 'p1',
      version_number: 1,
      status: 'approved',
      data: {},
      created_at: '2026-11-15T10:00:00Z',
      approved_by: 'u1',
      approved_at: '2026-11-16T10:00:00Z',
    },
    {
      id: 'v2',
      client_profile_id: 'p1',
      version_number: 2,
      status: 'draft',
      data: {},
      created_at: '2026-11-20T10:00:00Z',
      approved_by: null,
      approved_at: null,
    },
  ],
  c2: [
    {
      id: 'v3',
      client_profile_id: 'p2',
      version_number: 1,
      status: 'in_review',
      data: {},
      created_at: '2026-11-22T10:00:00Z',
      approved_by: null,
      approved_at: null,
    },
  ],
}

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      'Content-Type': 'application/json',
    },
  })
}

function fakeApi(signedIn = true, role: Role = 'reviewer') {
  const fetchMock = vi.fn(
    async (input: RequestInfo | URL) => {
      const url = String(input)

      if (url === '/api/v1/me') {
        return signedIn
          ? json(200, { ...USER, role })
          : json(401, {})
      }

      if (url === '/api/v1/reviews') {
        return json(200, [])
      }

      if (url === '/api/v1/clients') {
        return json(200, CLIENTS)
      }

      for (const client of CLIENTS) {

        if (
                 url === `/api/v1/clients/${client.id}/profile-versions`
        ) {
        return json(200, VERSIONS[client.id] ?? [])
        }
        if (url === `/api/v1/clients/${client.id}`) {
          return json(200, client)
        }

        if (
          url === `/api/v1/clients/${client.id}/documents`
        ) {
          return json(
            200,
            DOCUMENTS.filter(
              (document) =>
                document.client_id === client.id,
            ),
          )
        }
      }

      throw new Error(`Unexpected request: ${url}`)
    },
  )

  vi.stubGlobal('fetch', fetchMock)

  return fetchMock
}

function openAt(path: string, enabled = true) {
  vi.stubEnv(
    'FEATURE_BRAIN',
    enabled ? 'true' : 'false',
  )

  window.location.hash = path

  return render(<App />)
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.unstubAllEnvs()
  window.location.hash = ''
})

test('the Brain tab opens the client list', async () => {
  fakeApi()
  openAt('#/')

  await userEvent.click(
    await screen.findByRole('link', {
      name: 'Brain',
    }),
  )

  expect(
    await screen.findByRole('heading', {
      name: 'Clients',
    }),
  ).toBeInTheDocument()

  expect(
    await screen.findByText('Atelier Reno'),
  ).toBeInTheDocument()

  expect(
    screen.getByText('Hudson Decks'),
  ).toBeInTheDocument()
})

test('selecting a client opens its details and sources', async () => {
  const fetchMock = fakeApi()

  openAt('#/brain')

  await userEvent.click(
    await screen.findByRole('link', {
      name: /Atelier Reno/,
    }),
  )

  expect(
    await screen.findByRole('heading', {
      name: 'Atelier Reno',
    }),
  ).toBeInTheDocument()

  expect(
    screen.getByText('atelier-intake.txt'),
  ).toBeInTheDocument()

  expect(
    screen.queryByText('hudson-intake.txt'),
  ).not.toBeInTheDocument()

  expect(fetchMock).toHaveBeenCalledWith(
    '/api/v1/clients/c1/documents',
  )
})

test('switching clients displays only the selected client sources', async () => {
  fakeApi()

  openAt('#/brain')

  await userEvent.click(
    await screen.findByRole('link', {
      name: /Atelier Reno/,
    }),
  )

  await screen.findByText('atelier-intake.txt')

  await userEvent.click(
    screen.getByRole('link', {
      name: /Back to clients/i,
    }),
  )

  await userEvent.click(
    await screen.findByRole('link', {
      name: /Hudson Decks/,
    }),
  )

  expect(
    await screen.findByText('hudson-intake.txt'),
  ).toBeInTheDocument()

  expect(
    screen.queryByText('atelier-intake.txt'),
  ).not.toBeInTheDocument()
})

test.each(['staff', 'admin'] as const)(
  'Add sources navigates with the selected client ID for %s',
  async (role) => {
    fakeApi(true, role)
    openAt('#/brain/client?client=c2')

    await userEvent.click(
      await screen.findByRole('link', { name: /Add sources/i }),
    )

    expect(window.location.hash).toBe('#/sources/new?client=c2')
    expect(
      await screen.findByRole('heading', { name: /Add sources/i }),
    ).toBeInTheDocument()
  },
)

test('reviewers can see a client without an Add sources link', async () => {
  fakeApi()
  openAt('#/brain/client?client=c2')

  await screen.findByRole('heading', { name: 'Hudson Decks' })
  expect(screen.queryByRole('link', { name: /Add sources/i })).not.toBeInTheDocument()
})

test('the Brain tab is hidden when its feature is disabled', async () => {
  fakeApi()

  openAt('#/', false)

  await screen.findByRole('link', {
    name: 'Command',
  })

  expect(
    screen.queryByRole('link', {
      name: 'Brain',
    }),
  ).not.toBeInTheDocument()
})

test.each([
  '#/brain',
  '#/brain/client?client=c1',
])('blocks the disabled Brain route %s', async (path) => {
  const fetchMock = fakeApi()

  openAt(path, false)

  await screen.findByRole('link', {
    name: 'Command',
  })

  expect(window.location.hash).toBe('#/')

  expect(
    fetchMock.mock.calls.some(
      ([url]) =>
        String(url).startsWith('/api/v1/clients'),
    ),
  ).toBe(false)
})

test('signed-out users cannot access client information', async () => {
  const fetchMock = fakeApi(false)

  openAt('#/brain/client?client=c1')

  await screen.findByRole('heading', {
    name: /Welcome back/i,
  })

  expect(window.location.hash).toContain('#/login')

  expect(
    fetchMock.mock.calls.some(
      ([url]) =>
        String(url).startsWith('/api/v1/clients'),
    ),
  ).toBe(false)
})

test('displays the selected client profile versions and statuses', async () => {
  const fetchMock = fakeApi()

  openAt('#/brain/client?client=c1')

  expect(
    await screen.findByText('Version 2'),
  ).toBeInTheDocument()

  expect(
    screen.getByText('Version 1'),
  ).toBeInTheDocument()

  expect(
    screen.getByText('Approved'),
  ).toBeInTheDocument()

  expect(
    screen.getByText('Draft'),
  ).toBeInTheDocument()

  expect(fetchMock).toHaveBeenCalledWith(
    '/api/v1/clients/c1/profile-versions',
  )
})

test('switching clients displays only their own profile versions', async () => {
  fakeApi()

  openAt('#/brain/client?client=c1')

  await screen.findByText('Version 2')

  await userEvent.click(
    screen.getByRole('link', {
      name: /Back to clients/i,
    }),
  )

  await userEvent.click(
    await screen.findByRole('link', {
      name: /Hudson Decks/,
    }),
  )

  expect(
    await screen.findByText('In review'),
  ).toBeInTheDocument()

  expect(
    screen.getByText('Version 1'),
  ).toBeInTheDocument()

  expect(
    screen.queryByText('Version 2'),
  ).not.toBeInTheDocument()

  expect(
    screen.queryByText('Approved'),
  ).not.toBeInTheDocument()

  expect(
    screen.queryByText('Draft', { exact: true }),
  ).not.toBeInTheDocument()
})

test('a version history failure does not hide client sources', async () => {
  const fetchMock = fakeApi(true, 'admin')
  const original = fetchMock.getMockImplementation()!

  fetchMock.mockImplementation(async (input) => {
    if (String(input).endsWith('/profile-versions')) {
      return json(500, {})
    }

    return original(input)
  })

  openAt('#/brain/client?client=c1')

  expect(
    await screen.findByText("Couldn't load profile versions."),
  ).toBeInTheDocument()

  expect(
    screen.getByText('atelier-intake.txt'),
  ).toBeInTheDocument()

  expect(
    screen.getByRole('link', {
      name: /Add sources/i,
    }),
  ).toBeInTheDocument()
})


test('staff can view client sources without accessing profile versions', async () => {
  const fetchMock = fakeApi()
  const original = fetchMock.getMockImplementation()!

  fetchMock.mockImplementation(async (input) => {
    const url = String(input)

    if (url === '/api/v1/me') {
      return json(200, {
        ...USER,
        role: 'staff',
      })
    }

    if (url.endsWith('/profile-versions')) {
      return json(403, { detail: 'Forbidden' })
    }

    return original(input)
  })

  openAt('#/brain/client?client=c1')

  expect(
    await screen.findByText(
      'Profile versions are visible to reviewers and admins.',
    ),
  ).toBeInTheDocument()

  expect(
    screen.getByText('atelier-intake.txt'),
  ).toBeInTheDocument()

  expect(
    screen.getByRole('link', {
      name: /Add sources/i,
    }),
  ).toBeInTheDocument()

  expect(
    screen.queryByRole('button', {
      name: 'Retry versions',
    }),
  ).not.toBeInTheDocument()

  expect(
    screen.queryByText("Couldn't load profile versions."),
  ).not.toBeInTheDocument()
})
