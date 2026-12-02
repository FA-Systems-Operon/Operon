// AI contribution: 50% or more
import { act, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import type { ProfileVersion } from '../api'
import ClientProfileVersions from './ClientProfileVersions'

function version(
  overrides: Partial<ProfileVersion> = {},
): ProfileVersion {
  return {
    id: 'v1',
    client_profile_id: 'p1',
    version_number: 1,
    status: 'draft',
    data: {},
    created_at: '2026-11-10T10:00:00Z',
    approved_by: null,
    approved_at: null,
    ...overrides,
  }
}

const VERSIONS: ProfileVersion[] = [
  version({
    id: 'v1',
    version_number: 1,
    status: 'approved',
  }),
  version({
    id: 'v2',
    version_number: 2,
    status: 'draft',
  }),
]

function reply(status: number, body: unknown) {
  return Promise.resolve({
    ok: status < 400,
    status,
    json: () => Promise.resolve(body),
  } as Response)
}

function mockVersions(...replies: Promise<Response>[]) {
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

test('requests versions for the selected client', async () => {
  const fetchMock = mockVersions(reply(200, VERSIONS))

  render(<ClientProfileVersions clientId="c1" />)

  await screen.findByText('Version 2')

  expect(fetchMock).toHaveBeenCalledWith(
    '/api/v1/clients/c1/profile-versions',
  )
})

test('displays a loading state', async () => {
  mockVersions(reply(200, VERSIONS))

  render(<ClientProfileVersions clientId="c1" />)

  expect(screen.getByRole('status')).toHaveTextContent(
    'Loading profile versions',
  )

  await screen.findByText('Version 2')

  expect(
    screen.queryByRole('status'),
  ).not.toBeInTheDocument()
})

test('displays all versions and their statuses', async () => {
  mockVersions(reply(200, VERSIONS))

  render(<ClientProfileVersions clientId="c1" />)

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
})

test('displays an empty state when no versions exist', async () => {
  mockVersions(reply(200, []))

  render(<ClientProfileVersions clientId="c1" />)

  expect(
    await screen.findByText(
      'No profile versions available.',
    ),
  ).toBeInTheDocument()
})

test('groups versions belonging to different profiles', async () => {
  mockVersions(
    reply(200, [
      ...VERSIONS,
      version({
        id: 'v3',
        client_profile_id: 'p2',
        version_number: 1,
        status: 'in_review',
      }),
    ]),
  )

  render(<ClientProfileVersions clientId="c1" />)

  const firstProfile = (
    await screen.findByRole('heading', {
      name: 'Profile 1',
    })
  ).closest('section')!

  const secondProfile = screen
    .getByRole('heading', { name: 'Profile 2' })
    .closest('section')!

  expect(
    within(firstProfile).getAllByRole('listitem'),
  ).toHaveLength(2)

  expect(
    within(secondProfile).getAllByRole('listitem'),
  ).toHaveLength(1)

  expect(
    within(secondProfile).getByText('In review'),
  ).toBeInTheDocument()
})

test('displays an error when the request fails', async () => {
  mockVersions(reply(500, {}))

  render(<ClientProfileVersions clientId="c1" />)

  expect(
    await screen.findByRole('alert'),
  ).toHaveTextContent("Couldn't load profile versions.")

  expect(
    screen.getByRole('button', {
      name: 'Retry versions',
    }),
  ).toBeInTheDocument()
})

test('retries after an API failure', async () => {
  const fetchMock = mockVersions(
    reply(500, {}),
    reply(200, VERSIONS),
  )

  render(<ClientProfileVersions clientId="c1" />)

  await screen.findByRole('alert')

  await userEvent.click(
    screen.getByRole('button', {
      name: 'Retry versions',
    }),
  )

  expect(
    await screen.findByText('Version 2'),
  ).toBeInTheDocument()

  expect(
    screen.queryByRole('alert'),
  ).not.toBeInTheDocument()

  expect(fetchMock).toHaveBeenCalledTimes(2)
})

test('ignores outdated responses after unmounting', async () => {
  let resolveOldRequest!: (response: Response) => void

  const oldRequest = new Promise<Response>((resolve) => {
    resolveOldRequest = resolve
  })

  mockVersions(
    oldRequest,
    reply(200, []),
  )

  const { unmount } = render(
    <ClientProfileVersions clientId="c1" />,
  )

  unmount()

  render(<ClientProfileVersions clientId="c2" />)

  await screen.findByText('No profile versions available.')

  await act(async () => {
    resolveOldRequest(await reply(200, VERSIONS))
  })

  expect(
    screen.queryByText('Version 2'),
  ).not.toBeInTheDocument()

  expect(
    screen.getByText('No profile versions available.'),
  ).toBeInTheDocument()
})

test('displays a permission message without retry on 403', async () => {
  const fetchMock = mockVersions(
    reply(403, { detail: 'Forbidden' }),
  )

  render(<ClientProfileVersions clientId="c1" />)

  expect(
    await screen.findByText(
      'Profile versions are visible to reviewers and admins.',
    ),
  ).toBeInTheDocument()

  expect(
    screen.queryByRole('button', {
      name: 'Retry versions',
    }),
  ).not.toBeInTheDocument()

  expect(
    screen.queryByRole('alert'),
  ).not.toBeInTheDocument()

  expect(fetchMock).toHaveBeenCalledTimes(1)
})