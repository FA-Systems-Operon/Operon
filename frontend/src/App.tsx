
import { useEffect, useRef, useState, type ReactNode } from 'react'
import './App.css'
import type { OnboardingJob } from './api'
import TopNav, { type Tab } from './components/TopNav'
import { isEnabled, isHiddenPage } from './features'
import AddSourcesPage from './pages/AddSourcesPage'
import CommandPage from './pages/CommandPage'
import DraftProgressPage from './pages/DraftProgressPage'
import PlaceholderPage from './pages/PlaceholderPage'
import ReviewDraftPage from './pages/ReviewDraftPage'
import ReviewInboxPage from './pages/ReviewInboxPage'
import StatusPage from './pages/StatusPage'
import LoginPage from './pages/LoginPage'
import AcceptInvitePage from './pages/AcceptInvitePage'
import InviteUserPage from './pages/InviteUserPage'
import AuditLogPage from './pages/AuditLogPage'
import BrainPage from './pages/BrainPage'
import ClientPage from './pages/ClientPage'


import ClientAccessPage from './pages/ClientAccessPage'

import {
  getCurrentUser,
  isPublicRoute,
  logout,
  type AuthStatus,
  type AuthUser,
} from './auth'
import { draftProgressHref, useRoute } from './router'

type Page = {
  tab: Tab | null
  content: ReactNode
}

function canReviewDrafts(user: AuthUser | null): boolean {
  return user?.role === 'reviewer' || user?.role === 'admin'
}

// Once both files are saved and the draft has started, follow it on its own page.
function showProgress(job: OnboardingJob) {
  window.location.hash = draftProgressHref(job.client_id, job.id)
}

// Add sources and draft progress belong to a client's Brain page. While Brain is
// hidden (#160) they're reached from Command's New intake, so Command is marked.
function sourcesTab(): Tab {
  return isEnabled('brain') ? 'brain' : 'command'
}

// To add a page: add a case here, and a tab in TopNav if it belongs in the menu.
// An unfinished page also gets a flag in features.ts.
function pageFor(
  path: string,
  query: URLSearchParams,
  onSignedIn: (user: AuthUser) => void,
  currentUser: AuthUser | null,
): Page {
  const canReview = canReviewDrafts(currentUser)
  const canUseIntake = currentUser?.role === 'staff' || currentUser?.role === 'admin'
  if ((path === '/reviews' || path === '/reviews/draft') && !canReview) {
    return { tab: null, content: <p role="alert">Only Reviewers and Admins can open Reviews.</p> }
  }
  if ((path === '/sources/new' || path === '/sources/draft') && !canUseIntake) {
    return { tab: null, content: <p role="alert">Only Staff and Admins can open intake pages.</p> }
  }

  switch (path) {
    case '/login':
      return {
        tab: null,
        content: <LoginPage next={query.get('next')} onSignedIn={onSignedIn} />,
      }

    case '/accept-invite':
      return {
        tab: null,
        content: (
          <AcceptInvitePage token={query.get('token')} onSignedIn={onSignedIn} />
        ),
      }

    case '/':
      return {
        tab: 'command',
        content: <CommandPage canStartIntake={canUseIntake} />,
      }

    case '/brain':
      return {
        tab: 'brain',
        content: <BrainPage />,
      }
    case '/brain/client': {
      const clientId = query.get('client')

      return {
        tab: 'brain',
        content: (
          <ClientPage
            key={clientId ?? ''}
            clientId={clientId}
            canStartIntake={canUseIntake}
          />
        ),
      }
    }

    case '/workforce':
      return {
        tab: 'workforce',
        content: <PlaceholderPage title="Workforce" />,
      }

    case '/reviews':
      return { tab: 'reviews', content: <ReviewInboxPage /> }
    case '/reviews/draft': {
      const profileId = query.get('profile')
      const versionId = query.get('version')
      // Keep this profile's page mounted when a save advances its version.
      return {
        tab: 'reviews',
        content: (
          <ReviewDraftPage
            key={profileId ?? ''}
            profileId={profileId}
            versionId={versionId}
            canReview={canReview}
          />
        ),
      }
    }
    case '/sources/new': {
      const clientId = query.get('client')

      return {
        tab: sourcesTab(),
        content: (
          <AddSourcesPage
            key={clientId ?? ''}
            initialClientId={clientId}
            onDraftStarted={showProgress}
          />
        ),
      }
    }
    case '/sources/draft': {
      const clientId = query.get('client')
      const jobId = query.get('job')
      return {
        tab: sourcesTab(),
        content: (
          <DraftProgressPage
            key={`${clientId}/${jobId}`}
            clientId={clientId}
            jobId={jobId}
            canReview={canReview}
          />
        ),
      }
    }

    case '/invite':
      return { tab: null, content: <InviteUserPage user={currentUser} /> }

    case '/audit':
      return { tab: null, content: <AuditLogPage user={currentUser} /> }

    case '/access':
      return { tab: null, content: <ClientAccessPage user={currentUser} /> }

    case '/status':
      return { tab: null, content: <StatusPage /> }

    default:
      return {
        tab: null,
        content: <PlaceholderPage title="Page not found" />,
      }
  }
}

export default function App() {

  const sessionCheckVersion = useRef(0)
  const [isLoggingOut, setIsLoggingOut] = useState(false)
  const [logoutError, setLogoutError] = useState('')

  const { path, query } = useRoute()

  const [authStatus, setAuthStatus] =
    useState<AuthStatus>('loading')

  const [sessionError, setSessionError] = useState('')

  // Who is signed in (role-based screens will read this).
  const [currentUser, setCurrentUser] = useState<AuthUser | null>(null)

  // Called by the login and accept-invite pages. Without this the app would still
  // think the visitor is signed out and send them straight back to /login.
 
  function handleSignedIn(user: AuthUser) {
  // Invalidate any session check started before this successful login.
  sessionCheckVersion.current += 1

  setCurrentUser(user)
  setSessionError('')
  setAuthStatus('authenticated')
}

  // Check the session once when Operon loads.
  useEffect(() => {
  let active = true
  const version = ++sessionCheckVersion.current

  async function checkSession() {
    try {
      const user = await getCurrentUser()

      if (!active || version !== sessionCheckVersion.current) return

      setCurrentUser(user)
      setAuthStatus(user ? 'authenticated' : 'unauthenticated')
    } catch {
      if (!active || version !== sessionCheckVersion.current) return

      setSessionError(
        'Unable to check your session. Please try again.',
         )
       }
      }

     void checkSession()

      return () => {
       active = false
     }
  }, [])

  async function handleLogout() {
  if (isLoggingOut) return

  setIsLoggingOut(true)
  setLogoutError('')

  try {
    await logout()

    // Only mark the user signed out if the server confirms success.
    setCurrentUser(null)
    setAuthStatus('unauthenticated')
    window.location.hash = '#/login'
  } catch {
    setLogoutError('Unable to log out. Please try again.')
  } finally {
    setIsLoggingOut(false)
  }
}

  // Keep the original destination, including query parameters.
  useEffect(() => {
    if (
      authStatus === 'unauthenticated' &&
      !isPublicRoute(path)
    ) {
      const destination =
        path + (query.toString() ? `?${query.toString()}` : '')

      window.location.hash =
        `#/login?next=${encodeURIComponent(destination)}`
    }
  }, [authStatus, path, query])

  // A page whose feature flag is off goes to Command. replace() keeps the hidden
  // address out of the history, so Back doesn't land on it again.
  const hidden = isHiddenPage(path)
  useEffect(() => {
    if (hidden) window.location.replace('#/')
  }, [hidden])

  if (isPublicRoute(path)) {
  return pageFor(path, query, handleSignedIn, currentUser).content
}

  if (sessionError) {
    return (
      <div className="auth-page">
        <div className="auth-card">
          <h1>Connection problem</h1>
          <p role="alert">{sessionError}</p>
          <button
            className="auth-button"
            onClick={() => window.location.reload()}
          >
            Retry
          </button>
        </div>
      </div>
    )
  }

  // Never display protected UI while the session is being checked.
  if (authStatus === 'loading') {
    return (
      <div className="auth-page">
        <p>Checking your session...</p>
      </div>
    )
  }

  // Prevent protected content from rendering during redirect.
  if (
    authStatus === 'unauthenticated' &&
    !isPublicRoute(path)
  ) {
    return null
  }

  // Nothing to show while moving off a hidden page.
  if (hidden) return null

const page = pageFor(path, query, handleSignedIn, currentUser)

  return (
    <div className="app">
   <TopNav
  active={page.tab}
  path={path}
  onLogout={handleLogout}
  isAdmin={currentUser?.role === 'admin'}
  canReview={canReviewDrafts(currentUser)}
  isLoggingOut={isLoggingOut}
  logoutError={logoutError}
/>
<main className="page">{page.content}</main>
</div>
  )
}
