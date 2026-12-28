import { useEffect, useRef, useState, type MouseEvent, type ReactNode } from 'react'
import { Icon } from './Icon'
import { Brand } from '../Brand'
import type { Session } from '../auth/api'
import { MembersPage } from '../org/MembersPage'
import { InvitationsPage } from '../org/InvitationsPage'
import { DepartmentsPage } from '../org/DepartmentsPage'
import '../applications/applications.css'
import landscape from './landscape.svg'
import folder from './folder.svg'

const pages = [
  { id: 'overview', title: 'Overview', description: 'Your organization workspace' },
  { id: 'documents', title: 'Documents', description: 'Browse shared files' },
  { id: 'members', title: 'Members', description: 'View your team' },
  { id: 'invitations', title: 'Invitations', description: 'Review team invites' },
  { id: 'departments', title: 'Departments', description: 'Browse organization departments' },
  { id: 'settings', title: 'Settings', description: 'Organization profile and preferences' },
] as const

type Page = (typeof pages)[number]

function currentPage() {
  const path = window.location.pathname.replace(/\/$/, '')
  return path === '' || path === '/org' ? pages[0] : pages.find(page => path === '/org/' + page.id)
}

function PageLink({ page, children, className, active }: {
  page: Page
  children: ReactNode
  className: string
  active?: boolean
}) {
  function navigate(event: MouseEvent<HTMLAnchorElement>) {
    if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
    event.preventDefault()
    const path = event.currentTarget.pathname
    if (path !== window.location.pathname) {
      window.history.pushState(null, '', path)
      window.dispatchEvent(new PopStateEvent('popstate'))
    }
  }

  return (
    <a href={'/org/' + page.id} className={className} onClick={navigate}
      aria-current={active ? 'page' : undefined} aria-label={active !== undefined ? page.title : undefined}
      title={page.title}>
      {children}
    </a>
  )
}

function Sidebar({ page, organization, onClose }: { page?: Page; organization: string; onClose?: () => void }) {
  return (
    <div className="sidebar">
      <div className="brand flex items-center">
        <Brand />
        {onClose && <button className="icon-button ml-auto" onClick={onClose} aria-label="Close navigation"><Icon name="close" /></button>}
      </div>
      <div className="identity flex items-center gap-3" title={organization}>
        <span className="identity-icon shrink-0"><Icon name="building" /></span>
        <div className="side-label min-w-0">
          <div className="truncate font-semibold">{organization}</div>
          <div className="text-xs text-muted">Workspace</div>
        </div>
      </div>
      <nav aria-label="Workspace" className="flex flex-col gap-1">
        <p className="nav-label side-label">Navigation</p>
        {pages.map(item => (
          <PageLink key={item.id} page={item} active={page === item} className="nav-item">
            <Icon name={item.id} />
            <span className="side-label">{item.title}</span>
          </PageLink>
        ))}
      </nav>
    </div>
  )
}

function Overview() {
  return (
    <>
      <section className="welcome">
        <img src={landscape} alt="" />
        <div className="relative w-full">
          <h1>Welcome to KnowledgePilot AI</h1>
          <p>Your organization’s workspace for shared knowledge, documents, and collaboration.</p>
        </div>
      </section>
      <section aria-labelledby="quick-access">
        <h2 id="quick-access" className="mb-4">Quick access</h2>
        <div className="grid gap-3 sm:grid-cols-3 lg:gap-5">
          {pages.slice(1, 4).map(item => (
            <PageLink key={item.id} page={item} className="card shortcut">
              <span className={'tile ' + item.id}><Icon name={item.id} size={23} /></span>
              <div>
                <h3>{item.title}</h3>
                <p className="text-muted">{item.description}</p>
              </div>
              <span className="shortcut-arrow"><Icon name="arrow" size={19} /></span>
            </PageLink>
          ))}
        </div>
      </section>
      <section className="card" aria-labelledby="recent-documents">
        <div className="card-header">
          <h2 id="recent-documents" className="flex items-center gap-2.5">
            <Icon name="clock" /> Recent documents
          </h2>
          <PageLink page={pages[1]} className="text-link">View all <Icon name="arrow" size={16} /></PageLink>
        </div>
        <div className="empty-state">
          <img src={folder} width="112" height="82" alt="" />
          <h3>No recent documents</h3>
          <p>Documents you open will appear here for quick access.</p>
        </div>
      </section>
    </>
  )
}

function SectionPage({ page }: { page?: Page }) {
  return (
    <>
      <h1>{page?.title ?? 'Page not found'}</h1>
      <section className="card empty-state">
        <span className={'tile ' + (page?.id ?? '')}><Icon name={page?.id ?? 'overview'} size={24} /></span>
        <h2>{page?.description ?? 'This page isn’t available'}</h2>
        <p>{page ? 'This section is not available yet.' : 'Check the address or return to your workspace.'}</p>
        <PageLink className="button mt-5" page={pages[0]}>Back to overview</PageLink>
      </section>
    </>
  )
}

export function Workspace({ session, signOutButton, passwordForm }: {
  session: Extract<Session, { context: 'org' }>
  signOutButton: ReactNode
  passwordForm: ReactNode
}) {
  const [page, setPage] = useState(currentPage)
  const [collapsed, setCollapsed] = useState(false)
  const drawer = useRef<HTMLDialogElement>(null)
  const main = useRef<HTMLElement>(null)
  const title = page?.title ?? 'Page not found'

  useEffect(() => {
    document.title = title + ' · KnowledgePilot AI'
  }, [title])

  useEffect(() => {
    const desktop = window.matchMedia('(min-width: 48rem)')
    function closeDrawer() { drawer.current?.close() }
    function syncPage() {
      closeDrawer()
      setPage(currentPage())
      window.scrollTo(0, 0)
      main.current?.focus({ preventScroll: true })
    }
    window.addEventListener('popstate', syncPage)
    desktop.addEventListener('change', closeDrawer)
    return () => {
      window.removeEventListener('popstate', syncPage)
      desktop.removeEventListener('change', closeDrawer)
    }
  }, [])

  return (
    <div className={collapsed ? 'workspace collapsed' : 'workspace'}>
      <a href="#content" className="skip-link">Skip to content</a>
      <aside className="hidden md:block"><Sidebar page={page} organization={session.organization} /></aside>
      <dialog
        ref={drawer}
        aria-label="Workspace navigation"
        onKeyDown={event => {
          if (event.key === 'Escape') event.currentTarget.close()
        }}
        onClick={event => {
          if (event.target === event.currentTarget || (event.target as Element).closest('a')) {
            event.currentTarget.close()
          }
        }}
      >
        <Sidebar page={page} organization={session.organization} onClose={() => drawer.current?.close()} />
      </dialog>
      <div className="min-w-0">
        <header className="topbar">
          <button className="icon-button md:hidden" aria-label="Open navigation" aria-haspopup="dialog"
            onClick={() => drawer.current?.showModal()}><Icon name="menu" /></button>
          <button className="icon-button hidden md:grid" aria-expanded={!collapsed}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'} onClick={() => setCollapsed(!collapsed)}>
            <Icon name="panel" />
          </button>
          <div className="breadcrumb flex items-center gap-3">
            <span className="hidden sm:inline">Workspace</span>
            <span className="hidden text-slate-300 sm:inline" aria-hidden="true">/</span>
            <span className="font-semibold text-ink">{title}</span>
          </div>
          <div className="ml-auto flex items-center gap-3 sm:gap-5">
            <label className="search">
              <Icon name="search" size={18} />
              <input type="search" placeholder="Search workspace..." aria-label="Search workspace" disabled />
            </label>
            <button className="profile flex items-center gap-2" aria-label="User profile" popoverTarget="account">
              <span><Icon name="user" size={19} /></span>
              <Icon name="down" size={15} />
            </button>
            <div id="account" popover="auto" className="card account-menu">
              <p className="font-semibold">{session.user.full_name}</p>
              <p className="mb-4 text-muted">{session.user.email}</p>
              <a className="button-secondary mb-2 w-full" href="/org/settings">Change password</a>
              {signOutButton}
            </div>
          </div>
        </header>
        <main id="content" ref={main} tabIndex={-1}>
          {page?.id === 'overview' ? (
            <Overview />
          ) : page?.id === 'members' ? (
            <MembersPage session={session} />
          ) : page?.id === 'invitations' ? (
            <InvitationsPage session={session}
              key={[session.membership.id, session.membership.role, session.membership.managedDepartmentId].join(':')} />
          ) : page?.id === 'departments' ? (
            <DepartmentsPage session={session} />
          ) : page?.id === 'settings' ? (
            <><h1>Settings</h1>{passwordForm}</>
          ) : (
            <SectionPage page={page} />
          )}
        </main>
      </div>
    </div>
  )
}
