// AI contribution: 50% or more
import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import type { Client } from '../api'
import BrainPage from './BrainPage'
import { StrictMode } from 'react'

const CLIENTS: Client[] = [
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

function reply(status: number, body: unknown) {
  return Promise.resolve({
    ok: status < 400,
    status,
    json: () => Promise.resolve(body),
  } as Response)
}

function mockClients(...replies: Promise<Response>[]) {
  const fetchMock = vi.fn()

  for (const next of replies) {
    fetchMock.mockReturnValueOnce(next)
  }

  vi.stubGlobal('fetch', fetchMock)

  return fetchMock
}

afterEach(() => {
  vi.unstubAllGlobals()
})

test('displays the Brain page heading', () => {
  mockClients(reply(200, []))

  render(<BrainPage />)

  expect(
    screen.getByRole('heading', { name: 'Clients' }),
  ).toBeInTheDocument()
})

test('displays all clients returned by the API', async () => {
  mockClients(reply(200, CLIENTS))

  render(<BrainPage />)

  expect(
    await screen.findByRole('heading', {
      name: 'Atelier Reno',
    }),
  ).toBeInTheDocument()

  expect(
    screen.getByRole('heading', {
      name: 'Hudson Decks',
    }),
  ).toBeInTheDocument()

  expect(screen.getAllByRole('link')).toHaveLength(2)
})

test('each client links to its own details page', async () => {
  mockClients(reply(200, CLIENTS))

  render(<BrainPage />)

  const links = await screen.findAllByRole('link')

  expect(links[0]).toHaveAttribute(
    'href',
    '#/brain/client?client=c1',
  )

  expect(links[1]).toHaveAttribute(
    'href',
    '#/brain/client?client=c2',
  )
})

test('displays a loading state before clients arrive', async () => {
  mockClients(reply(200, CLIENTS))

  render(<BrainPage />)

  expect(screen.getByRole('status')).toHaveTextContent(
    'Loading clients',
  )

  await screen.findByText('Atelier Reno')

  expect(
    screen.queryByRole('status'),
  ).not.toBeInTheDocument()
})

test('displays an empty state when there are no clients', async () => {
  mockClients(reply(200, []))

  render(<BrainPage />)

  expect(
    await screen.findByText('No clients available.'),
  ).toBeInTheDocument()

  expect(
    screen.queryByRole('link'),
  ).not.toBeInTheDocument()
})

test('displays an error when the API request fails', async () => {
  mockClients(reply(500, {}))

  render(<BrainPage />)

  expect(
    await screen.findByRole('alert'),
  ).toHaveTextContent("Couldn't load clients.")

  expect(
    screen.getByRole('button', { name: 'Try again' }),
  ).toBeInTheDocument()
})

test('retries loading clients after an API failure', async () => {
  const fetchMock = mockClients(
    reply(500, {}),
    reply(200, CLIENTS),
  )

  render(<BrainPage />)

  await screen.findByRole('alert')

  await userEvent.click(
    screen.getByRole('button', { name: 'Try again' }),
  )

  expect(
    await screen.findByText('Atelier Reno'),
  ).toBeInTheDocument()

  expect(
    screen.queryByRole('alert'),
  ).not.toBeInTheDocument()

  expect(fetchMock).toHaveBeenCalledTimes(2)
})

test('ignores an outdated successful API response', async () => {
  let resolveOldRequest!: (response: Response) => void

  const oldRequest = new Promise<Response>((resolve) => {
    resolveOldRequest = resolve
  })

  mockClients(
    oldRequest,
    reply(200, []),
  )

  render(
    <StrictMode>
      <BrainPage />
    </StrictMode>,
  )

  await screen.findByText('No clients available.')

  await act(async () => {
    resolveOldRequest(await reply(200, CLIENTS))
  })

  expect(
    screen.getByText('No clients available.'),
  ).toBeInTheDocument()

  expect(
    screen.queryByText('Atelier Reno'),
  ).not.toBeInTheDocument()
})

test('ignores an outdated failed API response', async () => {
  let rejectOldRequest!: (error: Error) => void

  const oldRequest = new Promise<Response>((_, reject) => {
    rejectOldRequest = reject
  })

  mockClients(
    oldRequest,
    reply(200, CLIENTS),
  )

  render(
    <StrictMode>
      <BrainPage />
    </StrictMode>,
  )

  await screen.findByText('Atelier Reno')

  await act(async () => {
    rejectOldRequest(new Error('Failed to fetch'))
  })

  expect(
    screen.queryByRole('alert'),
  ).not.toBeInTheDocument()

  expect(
    screen.getByText('Atelier Reno'),
  ).toBeInTheDocument()
})