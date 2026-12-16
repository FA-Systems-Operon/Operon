import { useEffect, useState } from 'react'
import { listReviews } from '../api'
import { isEnabled, type Feature } from '../features'

export type Tab = 'command' | 'brain' | 'workforce' | 'reviews'

// A tab with a feature only shows when that flag is on (#160).
const TABS: { id: Tab; label: string; href: string; feature?: Feature }[] = [
  { id: 'command', label: 'Command', href: '#/' },
  { id: 'brain', label: 'Brain', href: '#/brain', feature: 'brain' },
  { id: 'workforce', label: 'Workforce', href: '#/workforce', feature: 'workforce' },
]


type TopNavProps = {
  active: Tab | null
  path: string
  onLogout: () => Promise<void>
  isLoggingOut: boolean
  logoutError?: string
  canReview: boolean
  isAdmin?: boolean
}

export default function TopNav({
  active,
  path,
  onLogout,
  isLoggingOut,
  logoutError,
  isAdmin = false,
  canReview,
}: TopNavProps) {
  const current = (tab: Tab) => (active === tab ? 'page' : undefined)
  // Drafts waiting for review. Keeps the last count while a refresh is on its way.
  const [waiting, setWaiting] = useState(0)

  // Fetched on every route change, every 30 seconds while the tab is visible, and as
  // soon as the tab is shown again, so a draft that finishes in the background shows up.
  useEffect(() => {
    if (!canReview) return

    // Only the newest request may set the count: an older reply that arrives late, or
    // one after the route has changed or the nav has closed, is ignored.
    let newest = 0
    function refresh() {
      const request = ++newest
      listReviews()
        .then((list) => {
          if (request === newest) setWaiting(list.length)
        })
        .catch(() => {
          // No error in the nav: just no badge.
          if (request === newest) setWaiting(0)
        })
    }
    function refreshIfVisible() {
      if (!document.hidden) refresh()
    }

    refresh()
    const timer = window.setInterval(refreshIfVisible, 30_000)
    document.addEventListener('visibilitychange', refreshIfVisible)
    return () => {
      newest++
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', refreshIfVisible)
    }
  }, [path, canReview])

  return (
    <header className="topnav">
      <div className="topnav-brand">
        <a className="brand" href="#/">
          <svg className="brand-mark" viewBox="0 0 24 24" aria-hidden="true">
            <rect width="24" height="24" rx="6" />
            <circle cx="12" cy="12" r="4.5" />
            <path d="M4 12h16" />
          </svg>
          Operon
        </a>
        <span className="topnav-org">FA Systems</span>
      </div>

      <nav aria-label="Main">
        <ul className="tabs">
          {TABS.filter((tab) => !tab.feature || isEnabled(tab.feature)).map((tab) => (
            <li key={tab.id}>
              <a className="tab" href={tab.href} aria-current={current(tab.id)}>
                {tab.label}
              </a>
            </li>
          ))}
        </ul>
      </nav>

<div className="topnav-actions">
  {canReview && (
    <a
      className="topnav-reviews"
      href="#/reviews"
      aria-current={current('reviews')}
      aria-label={waiting > 0 ? `Reviews, ${waiting} waiting` : undefined}
    >
      Reviews
      {/* The label already says the count, so the number isn't read twice. */}
      {waiting > 0 && (
        <span className="topnav-badge" aria-hidden="true">
          {waiting}
        </span>
      )}
    </a>
  )}

  {isAdmin && (
    <a className="topnav-reviews" href="#/invite">
      Invite
    </a>
  )}

  {isAdmin && (
    <a
      className="topnav-reviews"
      href="#/audit"
      aria-current={path === '/audit' ? 'page' : undefined}
    >
      Audit log
    </a>
  )}

  {isAdmin && (
    <a
      className="topnav-reviews"
      href="#/access"
      aria-current={path === '/access' ? 'page' : undefined}
    >
      Client access
    </a>
  )}

  <button
    type="button"
    className="topnav-logout"
    onClick={() => void onLogout()}
    disabled={isLoggingOut}
  >
    {isLoggingOut ? 'Logging out...' : 'Log out'}
  </button>

  {logoutError && <span role="alert">{logoutError}</span>}
</div>
    </header>
  )
}
