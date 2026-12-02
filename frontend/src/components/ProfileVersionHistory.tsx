// AI contribution: 50% or more
import type { ProfileVersion, ReviewStatus } from '../api'

type ProfileVersionHistoryProps = {
  versions: ProfileVersion[]
}

const STATUS_LABELS: Record<ReviewStatus, string> = {
  draft: 'Draft',
  in_review: 'In review',
  approved: 'Approved',
  rejected: 'Rejected',
  stale: 'Stale',
}

export default function ProfileVersionHistory({
  versions,
}: ProfileVersionHistoryProps) {
  if (versions.length === 0) {
    return (
      <p className="field-note">
        No profile versions available.
      </p>
    )
  }

  const sortedVersions = [...versions].sort(
    (a, b) =>
      b.version_number - a.version_number,
  )

  return (
    <ul className="brain-version-list">
      {sortedVersions.map((version) => (
        <li
          key={version.id}
          className="brain-version-item"
        >
          <div>
            <strong>
              Version {version.version_number}
            </strong>

            <p className="field-note">
              <time dateTime={version.created_at}>
                {new Date(
                  version.created_at,
                ).toLocaleString()}
              </time>
            </p>
          </div>

          <span
            className="brain-version-status"
            data-status={version.status}
          >
            {STATUS_LABELS[version.status]}
          </span>
        </li>
      ))}
    </ul>
  )
}