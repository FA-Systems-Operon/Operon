import { useEffect, useState } from 'react'
import {
  listClientProfileVersions,
  type ProfileVersion,
} from '../api'
import ProfileVersionHistory from './ProfileVersionHistory'

type ClientProfileVersionsProps = {
  clientId: string
}

export default function ClientProfileVersions({
  clientId,
}: ClientProfileVersionsProps) {
  const [versions, setVersions] =
    useState<ProfileVersion[] | null>(null)

  const [error, setError] = useState(false)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let active = true

    listClientProfileVersions(clientId)
      .then((result) => {
        if (active) {
          setVersions(result)
        }
      })
      .catch(() => {
        if (active) {
          setError(true)
        }
      })

    return () => {
      active = false
    }
  }, [clientId, attempt])

  function retry() {
    setError(false)
    setVersions(null)
    setAttempt((previous) => previous + 1)
  }

  if (error) {
    return (
      <div className="review-error">
        <p className="field-error" role="alert">
          Couldn't load profile versions.
        </p>

        <button
          className="button"
          type="button"
          onClick={retry}
        >
          Retry versions
        </button>
      </div>
    )
  }

  if (versions === null) {
    return (
      <p className="field-note" role="status">
        Loading profile versions…
      </p>
    )
  }

  if (versions.length === 0) {
    return <ProfileVersionHistory versions={[]} />
  }

  const profiles = new Map<string, ProfileVersion[]>()

  for (const version of versions) {
    const profileId = version.client_profile_id
    const existing = profiles.get(profileId) ?? []

    profiles.set(profileId, [...existing, version])
  }

  return (
    <div className="brain-profile-groups">
      {Array.from(profiles.entries()).map(
        ([profileId, profileVersions], index) => (
          <section
            key={profileId}
            className="brain-profile-group"
          >
            {profiles.size > 1 && (
              <h3>Profile {index + 1}</h3>
            )}

            <ProfileVersionHistory
              versions={profileVersions}
            />
          </section>
        ),
      )}
    </div>
  )
}