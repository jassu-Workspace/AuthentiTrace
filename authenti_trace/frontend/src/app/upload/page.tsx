'use client'

import { useState, useRef, useEffect, DragEvent, ChangeEvent } from 'react'
import { useRouter } from 'next/navigation'
import { apiUrl } from '@/lib/api'

function getErrorMessage(err: unknown): string {
  if (err instanceof Error) {
    return err.message
  }
  return 'An unexpected error occurred during analysis.'
}

export default function UploadPage() {
  const [file, setFile] = useState<File | null>(null)
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)
  const [isDragging, setIsDragging] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [elapsedMs, setElapsedMs] = useState(0)

  const timerRef = useRef<NodeJS.Timeout | null>(null)
  const router = useRouter()

  // Clean up object URLs on unmount or file change
  useEffect(() => {
    return () => {
      if (previewUrl) {
        URL.revokeObjectURL(previewUrl)
      }
    }
  }, [previewUrl])

  const selectFile = (selectedFile: File) => {
    if (previewUrl) {
      URL.revokeObjectURL(previewUrl)
      setPreviewUrl(null)
    }

    setFile(selectedFile)
    setError('')

    if (selectedFile.type.startsWith('image/')) {
      const url = URL.createObjectURL(selectedFile)
      setPreviewUrl(url)
    }
  }

  const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files.length > 0) {
      selectFile(e.target.files[0])
    }
  }

  const handleDragOver = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault()
    e.stopPropagation()
    setIsDragging(true)
  }

  const handleDragLeave = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault()
    e.stopPropagation()
    setIsDragging(false)
  }

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault()
    e.stopPropagation()
    setIsDragging(false)

    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      selectFile(e.dataTransfer.files[0])
    }
  }

  const handleClearFile = (e: React.MouseEvent) => {
    e.stopPropagation()
    if (previewUrl) {
      URL.revokeObjectURL(previewUrl)
      setPreviewUrl(null)
    }
    setFile(null)
    setError('')
  }

  const handleUpload = async () => {
    if (!file) {
      setError('Please select a media file to verify.')
      return
    }

    setLoading(true)
    setError('')
    setElapsedMs(0)

    const startTime = Date.now()
    timerRef.current = setInterval(() => {
      setElapsedMs(Date.now() - startTime)
    }, 50)

    const formData = new FormData()
    formData.append('file', file)

    try {
      const response = await fetch(apiUrl('/api/v1/upload/'), {
        method: 'POST',
        body: formData,
      })

      if (!response.ok) {
        let detail = `Verification failed. Server returned ${response.status}`
        try {
          const payload = await response.json()
          if (payload?.detail) {
            detail = payload.detail
          }
        } catch {}
        throw new Error(detail)
      }

      const report = await response.json()
      // Real-time direct navigation: zero caching, pure ground truth from backend
      router.push(`/report/${report.id}`)
    } catch (err: unknown) {
      setError(getErrorMessage(err))
      setLoading(false)
    } finally {
      if (timerRef.current) {
        clearInterval(timerRef.current)
        timerRef.current = null
      }
    }
  }

  const formatElapsed = (ms: number): string => {
    const totalSec = (ms / 1000).toFixed(2)
    const [sec, centis] = totalSec.split('.')
    const paddedSec = sec.padStart(2, '0')
    return `00:${paddedSec}.${centis}s`
  }

  return (
    <main id="main-content" className="page page-upload">
      <section className="upload-intro">
        <p className="eyebrow">Real-Time Verification Intake</p>
        <h1 className="page-title">Run Verification</h1>
        <p className="upload-description">
          Upload an image, audio, or video file to run against the 5-layer Multi-Signal Trust Engine.
          Physical invariants, optical coherence, and cryptographic ledgers are verified in real time.
        </p>
      </section>

      <section className="upload-shell card-soft">
        {!loading ? (
          <>
            <div
              className={`upload-dropzone ${isDragging ? 'upload-dropzone-active' : ''}`}
              onDragOver={handleDragOver}
              onDragLeave={handleDragLeave}
              onDrop={handleDrop}
              onClick={() => document.getElementById('file-upload')?.click()}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  document.getElementById('file-upload')?.click()
                }
              }}
              aria-label="Upload drag and drop target"
            >
              <div className="upload-guidance">
                <h2>{isDragging ? 'Drop media file now' : 'Select or drop media file'}</h2>
                <p>Supported formats: JPEG, PNG, WEBP, MP4, MP3. Maximum upload size: 50 MB.</p>
              </div>

              <input
                type="file"
                id="file-upload"
                className="sr-only-input"
                onChange={handleFileChange}
                accept="image/*,video/*,audio/*"
              />

              {!file && (
                <button
                  type="button"
                  className="btn btn-secondary upload-file-trigger"
                  onClick={(e) => {
                    e.stopPropagation()
                    document.getElementById('file-upload')?.click()
                  }}
                >
                  Choose Local File
                </button>
              )}

              {file && (
                <div className="upload-preview-container" onClick={(e) => e.stopPropagation()}>
                  {previewUrl && (
                    <img
                      src={previewUrl}
                      alt="Selected media preview"
                      className="upload-preview-image"
                    />
                  )}
                  <div className="upload-preview-meta">
                    <span>
                      <strong>{file.name}</strong> ({(file.size / 1024 / 1024).toFixed(2)} MB)
                    </span>
                    <button
                      type="button"
                      className="btn-remove-file"
                      onClick={handleClearFile}
                      aria-label="Remove selected file"
                    >
                      ✕ Clear
                    </button>
                  </div>
                </div>
              )}
            </div>

            {error && <p className="upload-error" role="alert">{error}</p>}

            <button
              onClick={handleUpload}
              className="btn btn-primary upload-submit-btn"
              disabled={!file || loading}
              type="button"
            >
              Scan Authenticity
            </button>
          </>
        ) : (
          <div className="radar-hud-wrapper" aria-live="polite">
            <div className="radar-scanner-box">
              <span className="radar-crosshair-h" />
              <span className="radar-crosshair-v" />
              <span className="radar-concentric-inner" />
              <div className="radar-sweep-beam" />
              <div className="radar-target-dot" />
            </div>

            <div className="radar-hud-telemetry">
              <div className="realtime-live-badge">
                <span className="realtime-pulse-dot" /> Real-Time Forensic Stream
              </div>
              <div className="hud-elapsed-counter">{formatElapsed(elapsedMs)}</div>
              <p className="hud-stream-caption">
                Executing 2D FFT spectral lattice, silicon PRNU noise inspection, C2PA provenance extraction, and SHA-256 ledger chaining...
              </p>
            </div>
          </div>
        )}
      </section>
    </main>
  )
}
