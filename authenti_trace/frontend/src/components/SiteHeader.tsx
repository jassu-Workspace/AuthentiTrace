'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'

export function SiteHeader() {
  const pathname = usePathname()

  const isUpload = pathname === '/upload'
  const isDashboard = pathname === '/dashboard'

  return (
    <header className="site-header">
      <div className="site-header-inner">
        <Link href="/" className="brand-mark" aria-label="AuthentiTrace home">
          <span className="brand-dot" aria-hidden="true" />
          <span>AuthentiTrace</span>
        </Link>

        <nav className="site-nav" aria-label="Primary">
          <Link
            href="/upload"
            className={`site-nav-link ${isUpload ? 'site-nav-link-active' : ''}`}
          >
            Verify Media
          </Link>
          <Link
            href="/dashboard"
            className={`site-nav-link ${isDashboard ? 'site-nav-link-active' : ''}`}
          >
            Dashboard
          </Link>
        </nav>
      </div>
    </header>
  )
}
