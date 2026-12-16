// AI contribution: 50% or more
import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import type { Client, SourceDocument } from '../api'
import ClientPage from './ClientPage'

const CLIENT: Client = {
  id: 'c1',
  name: 'Atelier Reno',
  created_at: '2026-11-10T10:00:00Z',
}

const DOCUMENTS: SourceDocument[] = [
  {
    id: 'd1',
    client_id: 'c1',
    original_filename: 'sales-call.txt',
    content_type: 'text/plain',
    size_bytes: 1024,
    sha256: 'hash1',
    kind: 'transcript',
    uploaded_at: '2026-11-12T10:00:00Z',
  },
  {
    id: 'd2',
    client_id: 'c1',
    original_filename: 'intake-form.pdf',
    content_type: 'application/pdf',
    size_bytes: 2048,
    sha256: 'hash2',
    kind: 'intake',
    uploaded_at: '2026-11-13T10:00:00Z',
  },
  {
    id: 'd3',
    client_id: 'c1',
    original_filename: 'notes.txt',
    content_type: 'text/plain',
    size_bytes: 512,
    sha256: 'hash3',
    kind: null,
    uploaded_at: '2026-11-14T10:00:00Z',
  },
]

function reply(status: number, body: unknown) {
  return Promise.resolve({
    ok: status < 400,
    status,
    json: () => Promise.resolve(body),
  } as Response)
}

function mockRequests(...replies: Promise<Response>[]) {
  const fetchMock = vi.fn(
    (input: RequestInfo | URL) => {
      const url = String(input)

      if (url.endsWith('/profile-versions')) {
        return reply(200, [])
      }

      const next = replies.shift()

      if (!next) {
        throw new Error(`Unexpected request: ${url}`)
      }

      return next
    },
  )

  vi.stubGlobal('fetch', fetchMock)

  return fetchMock
}

afterEach(() => {
  vi.unstubAllGlobals()
})

test('displays the selected client name', async () => {
  mockRequests(
    reply(200, CLIENT),
    reply(200, DOCUMENTS),
  )

  render(<ClientPage clientId="c1" />)

  expect(
    await screen.findByRole('heading', {
      name: 'Atelier Reno',
    }),
  ).toBeInTheDocument()
})

test('displays all source documents', async () => {
  mockRequests(
    reply(200, CLIENT),
    reply(200, DOCUMENTS),
  )

  render(<ClientPage clientId="c1" />)

  expect(
    await screen.findByText('sales-call.txt'),
  ).toBeInTheDocument()

  expect(
  screen.getByText(/Call transcript with the client/),
).toBeInTheDocument()

  expect(
    screen.getByText('intake-form.pdf'),
  ).toBeInTheDocument()

  expect(
    screen.getByText('notes.txt'),
  ).toBeInTheDocument()

  expect(
    screen.getByRole('heading', {
      name: 'Sources · 3',
    }),
  ).toBeInTheDocument()
})

test('requests information for the selected client only', async () => {
  const fetchMock = mockRequests(
    reply(200, CLIENT),
    reply(200, DOCUMENTS),
  )

  render(<ClientPage clientId="c1" />)

  await screen.findByText('sales-call.txt')

  expect(fetchMock).toHaveBeenCalledWith(
    '/api/v1/clients/c1',
  )

  expect(fetchMock).toHaveBeenCalledWith(
    '/api/v1/clients/c1/documents',
  )

  expect(fetchMock).toHaveBeenCalledWith(
  '/api/v1/clients/c1/profile-versions',
  )
})

test('Add sources links to the selected client', async () => {
  mockRequests(
    reply(200, CLIENT),
    reply(200, DOCUMENTS),
  )

  render(<ClientPage clientId="c1" canStartIntake />)

  const link = await screen.findByRole('link', {
    name: /Add sources/i,
  })

  expect(link).toHaveAttribute(
    'href',
    '#/sources/new?client=c1',
  )
})

test('provides navigation back to the client list', async () => {
  mockRequests(
    reply(200, CLIENT),
    reply(200, []),
  )

  render(<ClientPage clientId="c1" />)

  await screen.findByText('No profile versions available.')

  expect(
    screen.getByRole('link', {
      name: /Back to clients/i,
    }),
  ).toHaveAttribute('href', '#/brain')
})

test('displays a loading state', async () => {
  mockRequests(
    reply(200, CLIENT),
    reply(200, []),
  )

  render(<ClientPage clientId="c1" />)

  expect(
    screen.getByRole('status'),
  ).toHaveTextContent('Loading client information')

  await screen.findByText('Atelier Reno')

  await screen.findByText('No profile versions available.')

  expect(
    screen.queryByRole('status'),
  ).not.toBeInTheDocument()
})

test('displays an empty sources state', async () => {
  mockRequests(
    reply(200, CLIENT),
    reply(200, []),
  )

  render(<ClientPage clientId="c1" />)

  expect(
    await screen.findByText(
      'No source documents available.',
    ),
  ).toBeInTheDocument()
})

test('handles a missing client ID', () => {
  const fetchMock = mockRequests()

  render(<ClientPage clientId={null} />)

  expect(
    screen.getByRole('alert'),
  ).toHaveTextContent('No client selected.')

  expect(fetchMock).not.toHaveBeenCalled()
})

test('handles a client that does not exist', async () => {
  mockRequests(
    reply(404, { detail: 'Client not found' }),
    reply(200, []),
  )

  render(<ClientPage clientId="c1" />)

  expect(
    await screen.findByRole('alert'),
  ).toHaveTextContent('Client not found.')
})

test('handles an API failure', async () => {
  mockRequests(
    reply(500, {}),
    reply(200, []),
  )

  render(<ClientPage clientId="c1" />)

  expect(
    await screen.findByRole('alert'),
  ).toHaveTextContent(
    "Couldn't load client information.",
  )
})

test('retries after an API failure', async () => {
  const fetchMock = mockRequests(
    reply(500, {}),
    reply(200, []),
    reply(200, CLIENT),
    reply(200, DOCUMENTS),
  )

  render(<ClientPage clientId="c1" />)

  await screen.findByRole('alert')

  await userEvent.click(
    screen.getByRole('button', {
      name: 'Try again',
    }),
  )

  expect(
    await screen.findByText('Atelier Reno'),
  ).toBeInTheDocument()

  expect(
    screen.queryByRole('alert'),
  ).not.toBeInTheDocument()

  expect(fetchMock).toHaveBeenCalledTimes(5)
})

const SECOND_CLIENT: Client = {
  id: 'c2',
  name: 'Hudson Decks',
  created_at: '2026-11-15T10:00:00Z',
}

const SECOND_DOCUMENT: SourceDocument = {
  ...DOCUMENTS[0],
  id: 'd4',
  client_id: 'c2',
  original_filename: 'hudson-intake.txt',
}

test('displays only the newly selected client information', async () => {
  mockRequests(
    reply(200, CLIENT),
    reply(200, DOCUMENTS),
    reply(200, SECOND_CLIENT),
    reply(200, [SECOND_DOCUMENT]),
  )

  const { rerender } = render(
    <ClientPage clientId="c1" canStartIntake />,
  )

  await screen.findByText('Atelier Reno')

  rerender(<ClientPage clientId="c2" canStartIntake />)

  expect(
    screen.queryByText('Atelier Reno'),
  ).not.toBeInTheDocument()

  expect(
    screen.queryByText('sales-call.txt'),
  ).not.toBeInTheDocument()

  expect(
    await screen.findByText('Hudson Decks'),
  ).toBeInTheDocument()

  expect(
    screen.getByText('hudson-intake.txt'),
  ).toBeInTheDocument()

  expect(
    screen.getByRole('link', { name: /Add sources/i }),
  ).toHaveAttribute(
    'href',
    '#/sources/new?client=c2',
  )
})

test('ignores an old client response after switching clients', async () => {
  let resolveOldRequest!: (response: Response) => void

  const oldRequest = new Promise<Response>((resolve) => {
    resolveOldRequest = resolve
  })

  mockRequests(
    oldRequest,
    reply(200, DOCUMENTS),
    reply(200, SECOND_CLIENT),
    reply(200, [SECOND_DOCUMENT]),
  )

  const { rerender } = render(
    <ClientPage clientId="c1" />,
  )

  rerender(<ClientPage clientId="c2" />)

  await screen.findByText('Hudson Decks')

  await act(async () => {
    resolveOldRequest(await reply(200, CLIENT))
  })

  expect(
    screen.getByText('Hudson Decks'),
  ).toBeInTheDocument()

  expect(
    screen.queryByText('Atelier Reno'),
  ).not.toBeInTheDocument()

  expect(
    screen.queryByText('sales-call.txt'),
  ).not.toBeInTheDocument()
})

test('ignores an old client error after switching clients', async () => {
  let rejectOldRequest!: (error: Error) => void

  const oldRequest = new Promise<Response>((_, reject) => {
    rejectOldRequest = reject
  })

  mockRequests(
    oldRequest,
    reply(200, DOCUMENTS),
    reply(200, SECOND_CLIENT),
    reply(200, [SECOND_DOCUMENT]),
  )

  const { rerender } = render(
    <ClientPage clientId="c1" />,
  )

  rerender(<ClientPage clientId="c2" />)

  await screen.findByText('Hudson Decks')

  await act(async () => {
    rejectOldRequest(new Error('Failed to fetch'))
  })

  expect(
    screen.queryByRole('alert'),
  ).not.toBeInTheDocument()

  expect(
    screen.getByText('Hudson Decks'),
  ).toBeInTheDocument()
})