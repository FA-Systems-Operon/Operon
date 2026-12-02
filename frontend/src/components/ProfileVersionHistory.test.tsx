// AI contribution: 50% or more
import { render, screen, within } from '@testing-library/react'
import { expect, test } from 'vitest'
import type { ProfileVersion } from '../api'
import ProfileVersionHistory from './ProfileVersionHistory'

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
    status: 'stale',
  }),
  version({
    id: 'v2',
    version_number: 2,
    status: 'approved',
  }),
  version({
    id: 'v3',
    version_number: 3,
    status: 'rejected',
  }),
  version({
    id: 'v4',
    version_number: 4,
    status: 'in_review',
  }),
  version({
    id: 'v5',
    version_number: 5,
    status: 'draft',
  }),
]

test('displays an empty version history', () => {
  render(<ProfileVersionHistory versions={[]} />)

  expect(
    screen.getByText('No profile versions available.'),
  ).toBeInTheDocument()
})

test('displays every profile version', () => {
  render(
    <ProfileVersionHistory versions={VERSIONS} />,
  )

  expect(
    screen.getAllByRole('listitem'),
  ).toHaveLength(5)
})

test('sorts versions from newest to oldest', () => {
  render(
    <ProfileVersionHistory versions={VERSIONS} />,
  )

  const rows = screen.getAllByRole('listitem')

  expect(
    within(rows[0]).getByText('Version 5'),
  ).toBeInTheDocument()

  expect(
    within(rows[4]).getByText('Version 1'),
  ).toBeInTheDocument()
})

test.each([
  ['Draft', 'draft'],
  ['In review', 'in_review'],
  ['Approved', 'approved'],
  ['Rejected', 'rejected'],
  ['Stale', 'stale'],
])('displays the %s status correctly', (label, status) => {
  render(
    <ProfileVersionHistory versions={VERSIONS} />,
  )

  expect(
    screen.getByText(label),
  ).toHaveAttribute('data-status', status)
})

test('displays the creation date of a version', () => {
  render(
    <ProfileVersionHistory versions={[version()]} />,
  )

  const row = screen.getByRole('listitem')

  expect(
    row.querySelector('time'),
  ).toHaveAttribute(
    'datetime',
    '2026-11-10T10:00:00Z',
  )
})

test('does not modify the original version order', () => {
  const versions = [...VERSIONS]

  render(
    <ProfileVersionHistory versions={versions} />,
  )

  expect(
    versions.map((item) => item.version_number),
  ).toEqual([1, 2, 3, 4, 5])
})