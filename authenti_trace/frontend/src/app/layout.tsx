import './globals.css'
import { ReactNode } from 'react'
import type { Metadata } from 'next'
import localFont from 'next/font/local'
import { SiteHeader } from '@/components/SiteHeader'

// Fonts are stored here so that a build never depends on the Google Fonts service.
const displayFont = localFont({
  src: './fonts/fraunces-latin.woff2',
  variable: '--font-display',
  weight: '500 700',
  adjustFontFallback: 'Times New Roman',
})

const bodyFont = localFont({
  src: './fonts/manrope-latin.woff2',
  variable: '--font-body',
  weight: '400 700',
})

export const metadata: Metadata = {
  title: 'AuthentiTrace',
  description: 'Multi-Signal Media Trust Infrastructure',
}

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body className={`${displayFont.variable} ${bodyFont.variable}`}>
        <a href="#main-content" className="skip-link">Skip to main content</a>

        <div className="site-backdrop" aria-hidden="true">
          <span className="site-glow site-glow-one" />
          <span className="site-glow site-glow-two" />
        </div>

        <SiteHeader />

        {children}
      </body>
    </html>
  )
}
