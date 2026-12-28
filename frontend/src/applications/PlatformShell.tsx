import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Brand } from '../Brand'
import { Icon } from '../workspace/Icon'
import type { Session } from '../auth/api'
import { formatRoleLabel } from './api'
import { ApplicationsPage } from './ApplicationsPage'
import { ApplicationDetailPage } from './ApplicationDetailPage'
import './applications.css'

const APPLICATION_ID_RE =
  /^\/platform\/applications\/([\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12})\/?$/i

function parsePlatformRoute(pathname: string): { view: 'list' } | { view: 'detail'; id: string } | { view: 'settings' } {
  if (/^\/platform\/settings\/?$/.test(pathname)) return { view: 'settings' }
  const match = pathname.match(APPLICATION_ID_RE)
  if (match) return { view: 'detail', id: match[1] }
  return { view: 'list' }
}

function navigatePlatform(path: string) {
  if (path !== window.location.pathname) {
    window.history.pushState(null, '', path)
    window.dispatchEvent(new PopStateEvent('popstate'))
  }
}

function PlatformSidebar({
  roleLabel,
  onClose,
}: {
  roleLabel: string
  onClose?: () => void
}) {
  return (
    <div className="sidebar">
      <div className="brand flex items-center">
        <Brand />
        {onClose && (
          <button
            type="button"
            className="icon-button ml-auto"
            onClick={onClose}
            aria-label="Close navigation"
          >
            <Icon name="close" />
          </button>
        )}
      </div>
      <div className="identity flex items-center gap-3" title="Platform Administration">
        <span className="identity-icon shrink-0">
          <Icon name="shield" />
        </span>
        <div className="side-label min-w-0">
          <div className="truncate font-semibold">Platform Admin</div>
          <div className="text-xs text-muted">{roleLabel}</div>
        </div>
      </div>
      <nav aria-label="Platform administration" className="flex flex-col gap-1">
        <p className="nav-label side-label">Navigation</p>
        <a
          href="/platform/applications"
          className="nav-item"
          aria-current="page"
          title="Applications"
          onClick={event => {
            if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
            event.preventDefault()
            navigatePlatform('/platform/applications')
          }}
        >
          <Icon name="documents" />
          <span className="side-label">Applications</span>
        </a>
      </nav>
    </div>
  )
}

export function PlatformShell({
  session,
  signOutButton,
  passwordForm,
}: {
  session: Extract<Session, { context: 'platform' }>
  signOutButton: ReactNode
  passwordForm: ReactNode
}) {
  const [route, setRoute] = useState(() => parsePlatformRoute(window.location.pathname))
  const [collapsed, setCollapsed] = useState(false)
  const drawer = useRef<HTMLDialogElement>(null)
  const main = useRef<HTMLElement>(null)
  const roleLabel = session.role ? formatRoleLabel(session.role) : 'Administrator'
  const pageTitle = route.view === 'settings' ? 'Settings' : route.view === 'detail' ? 'Application Details' : 'Applications'

  useEffect(() => {
    document.title = `${pageTitle} · Platform Administration · KnowledgePilot AI`
  }, [pageTitle])

  useEffect(() => {
    const desktop = window.matchMedia('(min-width: 48rem)')
    function closeDrawer() {
      drawer.current?.close()
    }
    function syncRoute() {
      closeDrawer()
      setRoute(parsePlatformRoute(window.location.pathname))
      window.scrollTo(0, 0)
      main.current?.focus({ preventScroll: true })
    }
    window.addEventListener('popstate', syncRoute)
    desktop.addEventListener('change', closeDrawer)
    return () => {
      window.removeEventListener('popstate', syncRoute)
      desktop.removeEventListener('change', closeDrawer)
    }
  }, [])

  return (
    <div className={collapsed ? 'workspace collapsed' : 'workspace'}>
      <a href="#content" className="skip-link">
        Skip to content
      </a>
      <aside className="hidden md:block">
        <PlatformSidebar roleLabel={roleLabel} />
      </aside>
      <dialog
        ref={drawer}
        aria-label="Platform navigation"
        onKeyDown={event => {
          if (event.key === 'Escape') event.currentTarget.close()
        }}
        onClick={event => {
          if (event.target === event.currentTarget || (event.target as Element).closest('a')) {
            event.currentTarget.close()
          }
        }}
      >
        <PlatformSidebar roleLabel={roleLabel} onClose={() => drawer.current?.close()} />
      </dialog>
      <div className="min-w-0">
        <header className="topbar">
          <button
            type="button"
            className="icon-button md:hidden"
            aria-label="Open navigation"
            aria-haspopup="dialog"
            onClick={() => drawer.current?.showModal()}
          >
            <Icon name="menu" />
          </button>
          <button
            type="button"
            className="icon-button hidden md:grid"
            aria-expanded={!collapsed}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            onClick={() => setCollapsed(!collapsed)}
          >
            <Icon name="panel" />
          </button>
          <div className="breadcrumb flex items-center gap-3">
            <span className="hidden sm:inline">Platform</span>
            <span className="hidden text-slate-300 sm:inline" aria-hidden="true">
              /
            </span>
            {route.view === 'detail' ? (
              <>
                <a
                  href="/platform/applications"
                  className="hidden text-muted hover:text-primary sm:inline"
                  onClick={event => {
                    if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
                    event.preventDefault()
                    navigatePlatform('/platform/applications')
                  }}
                >
                  Applications
                </a>
                <span className="hidden text-slate-300 sm:inline" aria-hidden="true">
                  /
                </span>
                <span className="font-semibold text-ink">Details</span>
              </>
            ) : (
              <span className="font-semibold text-ink">{pageTitle}</span>
            )}
          </div>
          <div className="ml-auto flex items-center gap-3 sm:gap-5">
            <button
              type="button"
              className="profile flex items-center gap-2"
              aria-label="User profile"
              popoverTarget="platform-account"
            >
              <span>
                <Icon name="user" size={19} />
              </span>
              <Icon name="down" size={15} />
            </button>
            <div id="platform-account" popover="auto" className="card account-menu">
              <p className="font-semibold">{session.user.full_name}</p>
              <p className="text-muted">{session.user.email}</p>
              <p className="mt-1 mb-4 text-xs font-medium text-primary">{roleLabel}</p>
              <a className="button-secondary mb-2 w-full" href="/platform/settings">Change password</a>
              {signOutButton}
            </div>
          </div>
        </header>
        <main id="content" ref={main} tabIndex={-1}>
          {route.view === 'settings' ? (
            <><h1>Settings</h1>{passwordForm}</>
          ) : route.view === 'detail' ? (
            <ApplicationDetailPage
              applicationId={route.id}
              onBack={() => navigatePlatform('/platform/applications')}
            />
          ) : (
            <ApplicationsPage
              onSelect={id => navigatePlatform(`/platform/applications/${id}`)}
            />
          )}
        </main>
      </div>
    </div>
  )
}
