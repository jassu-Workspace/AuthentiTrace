'use client'

import { useEffect, useState } from 'react'
import { useParams } from 'next/navigation'
import Link from 'next/link'
import { apiUrl } from '@/lib/api'

interface SignalMetadata {
  harmonic_spike_ratio?: number;
  ela_mean?: number;
  ela_std?: number;
  sensor_noise_var?: number;

  c2pa_detected?: boolean;
  camera_make?: string | null;
  camera_model?: string | null;
  software_signature?: string | null;
  bayer_peak_ratio?: number;

  focus_variance?: number;
  channel_correlation?: number;
  frame_count?: number;
  fps?: number;
  detected_bpm?: number;
  pulse_detected?: boolean;

  dhash_hex?: string;
  registry_hit?: boolean;

  verified_hash?: string;
  blacklist_hit?: boolean;

  [key: string]: unknown;
}

interface SignalItem {
  plugin_name: string;
  score: number;
  confidence: number;
  reasoning: string;
  metadata?: SignalMetadata;
}

interface Report {
  id: string;
  media_reference_id: string;
  file_hash: string;
  composite_score: number;
  risk_category: string;
  enforcement_action: string;
  previous_hash: string;
  current_hash: string;
  created_at: string;
  signal_telemetry: Record<string, SignalItem> | string;
}

export default function ReportPage() {
  const { id } = useParams()
  const reportId = Array.isArray(id) ? id[0] : id
  const [report, setReport] = useState<Report | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    if (!reportId) return;

    // Strict 100% Real-Time ground truth lookup from FastAPI
    fetch(apiUrl(`/api/v1/reports/${reportId}`))
      .then(res => {
        if (!res.ok) throw new Error('Report not found')
        return res.json()
      })
      .then(data => {
        setReport(data)
        setLoading(false)
      })
      .catch(err => {
        setError(err.message)
        setLoading(false)
      })
  }, [reportId])

  const handleCopyReceipt = () => {
    if (!report) return;
    const receiptData = {
      report_id: report.id,
      media_guid: report.media_reference_id,
      sha256: report.file_hash,
      ledger_block_hash: report.current_hash,
      previous_hash: report.previous_hash,
      composite_score: report.composite_score,
      risk_category: report.risk_category,
      created_at: report.created_at
    }
    navigator.clipboard.writeText(JSON.stringify(receiptData, null, 2))
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  // Safe multi-format parser for telemetry data (dict, JSON string, or array)
  const telemetryList: SignalItem[] = (() => {
    if (!report?.signal_telemetry) return []
    let data: unknown = report.signal_telemetry
    if (typeof data === 'string') {
      try {
        data = JSON.parse(data)
      } catch {
        return []
      }
    }
    if (Array.isArray(data)) return data as SignalItem[]
    if (typeof data === 'object' && data !== null) {
      return Object.values(data) as SignalItem[]
    }
    return []
  })()

  if (!reportId) {
    return (
      <main id="main-content" className="page page-report">
        <div className="card-soft report-inline-message">
          <p className="report-error-text">Invalid report id</p>
        </div>
      </main>
    )
  }

  if (loading) {
    return (
      <main id="main-content" className="page page-report">
        <div className="radar-hud-wrapper report-loader">
          <div className="radar-scanner-box">
            <span className="radar-crosshair-h" />
            <span className="radar-crosshair-v" />
            <span className="radar-concentric-inner" />
            <div className="radar-sweep-beam" />
            <div className="radar-target-dot" />
          </div>
          <p className="hud-stream-caption">Retrieving real-time cryptographic verdict from ledger...</p>
        </div>
      </main>
    )
  }

  if (error || !report) {
    return (
      <main id="main-content" className="page page-report">
        <div className="card-soft report-inline-message">
          <p className="report-error-text">{error}</p>
          <div style={{ marginTop: '1rem' }}>
            <Link href="/upload" className="btn btn-secondary btn-back-link">
              ← Verify Another File
            </Link>
          </div>
        </div>
      </main>
    )
  }

  const getBadgeClass = (risk: string) => {
    if (risk === 'LOW_RISK') return 'badge-low'
    if (risk === 'MEDIUM_RISK') return 'badge-medium'
    return 'badge-high'
  }

  const scoreToneClass =
    report.composite_score >= 75
      ? 'score-positive'
      : report.composite_score >= 40
      ? 'score-warning'
      : 'score-danger'

  const renderForensicBadges = (sig: SignalItem) => {
    const meta = sig.metadata || {}
    const badges = []

    // 1. ContentSignal physical metrics
    if (typeof meta.harmonic_spike_ratio === 'number') {
      const isClean = meta.harmonic_spike_ratio < 6.0
      badges.push(
        <span
          key="spike"
          className={`forensic-badge ${isClean ? 'forensic-badge-success' : 'forensic-badge-danger'}`}
        >
          ⚡ Harmonic Lattice: {meta.harmonic_spike_ratio} {isClean ? '(Natural Decay)' : '(Lattice Spike)'}
        </span>
      )
    }
    if (typeof meta.ela_mean === 'number') {
      badges.push(
        <span key="ela" className="forensic-badge forensic-badge-neutral">
          📊 ELA Deviation: {meta.ela_mean}
        </span>
      )
    }
    if (typeof meta.sensor_noise_var === 'number') {
      badges.push(
        <span key="noise" className="forensic-badge forensic-badge-neutral">
          🔬 Sensor Noise: {meta.sensor_noise_var}
        </span>
      )
    }

    // 2. RealitySignal provenance & hardware
    if (meta.camera_make && meta.camera_model) {
      badges.push(
        <span key="hardware" className="forensic-badge forensic-badge-success">
          📷 Hardware Sensor: {meta.camera_make} {meta.camera_model}
        </span>
      )
    }
    if (typeof meta.c2pa_detected === 'boolean') {
      badges.push(
        <span
          key="c2pa"
          className={`forensic-badge ${meta.c2pa_detected ? 'forensic-badge-success' : 'forensic-badge-neutral'}`}
        >
          🛡️ C2PA: {meta.c2pa_detected ? 'Verified Provenance' : 'Standard Web Media'}
        </span>
      )
    }
    if (typeof meta.bayer_peak_ratio === 'number' && meta.bayer_peak_ratio > 1.0) {
      badges.push(
        <span key="bayer" className="forensic-badge forensic-badge-neutral">
          📐 Bayer ISP Peak: {meta.bayer_peak_ratio}x
        </span>
      )
    }
    if (meta.software_signature) {
      badges.push(
        <span key="software" className="forensic-badge forensic-badge-danger">
          ⚠️ AI Signature: {meta.software_signature}
        </span>
      )
    }

    // 3. BehavioralSignal biometrics & sensor coupling
    if (typeof meta.detected_bpm === 'number' && meta.detected_bpm > 0) {
      badges.push(
        <span key="rppg" className="forensic-badge forensic-badge-success">
          ❤️ rPPG Heart Rate: {meta.detected_bpm} BPM (Living Circulation)
        </span>
      )
    }
    if (typeof meta.channel_correlation === 'number') {
      const isCoupled = meta.channel_correlation >= 0.60
      badges.push(
        <span
          key="channel"
          className={`forensic-badge ${isCoupled ? 'forensic-badge-success' : 'forensic-badge-warning'}`}
        >
          🌈 Sensor Channel Coupling: {meta.channel_correlation}
        </span>
      )
    }
    if (typeof meta.focus_variance === 'number') {
      badges.push(
        <span key="focus" className="forensic-badge forensic-badge-neutral">
          🔍 Optical Focus: {meta.focus_variance}
        </span>
      )
    }

    // 4. NetworkSignal dHash
    if (meta.dhash_hex) {
      badges.push(
        <span key="dhash" className="forensic-badge forensic-badge-neutral">
          🔗 Fingerprint: {String(meta.dhash_hex).substring(0, 8)}...
        </span>
      )
    }

    // 5. IntegritySignal
    if (typeof meta.blacklist_hit === 'boolean') {
      badges.push(
        <span
          key="integrity"
          className={`forensic-badge ${!meta.blacklist_hit ? 'forensic-badge-success' : 'forensic-badge-danger'}`}
        >
          ✓ SHA-256 Match: Clean
        </span>
      )
    }

    return badges.length > 0 ? <div className="forensic-badge-grid">{badges}</div> : null
  }

  return (
    <main id="main-content" className="page page-report">
      <div className="report-header-row animate-slide-down">
        <div>
          <p className="eyebrow">Cryptographic Verification Outcome</p>
          <h1 className="page-title">Trust Report</h1>
        </div>
        <div className="report-header-actions">
          <Link href="/upload" className="btn btn-secondary btn-back-link">
            ← Verify Another File
          </Link>
          <span className={`status-badge report-risk-badge ${getBadgeClass(report.risk_category)}`}>
            {report.risk_category.replace('_', ' ')}
          </span>
        </div>
      </div>

      <div className="report-layout-grid">
        <div className="report-left-column animate-scale-in">
          <section className="card-soft report-score-card">
            <h3>Weighted Trust Score</h3>
            <div className={`report-score-number ${scoreToneClass}`}>
              {Math.round(report.composite_score)}
            </div>
            <p>OUT OF 100</p>
          </section>

          <section className="card-soft report-ledger-card">
            <h3>Ledger Receipt</h3>
            <div className="ledger-detail-stack">
              <div className="ledger-detail-row">
                <span>Media GUID</span>
                <code>{report.media_reference_id}</code>
              </div>
              <div className="ledger-detail-row">
                <span>Computed SHA-256</span>
                <code>{report.file_hash}</code>
              </div>
              <div className="ledger-detail-row">
                <span>Cryptographic Block Hash</span>
                <code>{report.current_hash}</code>
              </div>
            </div>

            <button
              onClick={handleCopyReceipt}
              type="button"
              className="btn btn-secondary btn-copy-receipt"
            >
              {copied ? '✓ Receipt Copied to Clipboard!' : 'Copy Cryptographic Receipt'}
            </button>
          </section>
        </div>

        <section className="card-soft report-telemetry-card animate-scale-in">
          <h3>Signal Telemetry Breakdown</h3>
          <p>
            The engine executes physical, cryptographic, and biological invariant algorithms to establish ground truth.
          </p>

          {telemetryList.length === 0 ? (
            <p className="report-empty-telemetry">
              No signal telemetry breakdown available for this ledger record.
            </p>
          ) : (
            telemetryList.map((sig, i) => (
              <article
                key={sig.plugin_name || i}
                className="telemetry-row animate-stagger-item"
                style={{ animationDelay: `${i * 60}ms` }}
              >
                <div className="telemetry-row-header">
                  <strong>{sig.plugin_name}</strong>
                  <span className="telemetry-score-chip">
                    Score: <strong className={sig.score > 50 ? 'score-positive' : 'score-danger'}>{Number(sig.score).toFixed(1)}</strong>
                  </span>
                </div>
                <p className="telemetry-reasoning">{sig.reasoning}</p>

                {renderForensicBadges(sig)}

                <div className="telemetry-row-foot">
                  <span>Confidence: {(Number(sig.confidence || 0) * 100).toFixed(0)}%</span>
                </div>

                {sig.metadata && Object.keys(sig.metadata).length > 0 && (
                  <details className="telemetry-raw-details">
                    <summary className="telemetry-raw-summary">Inspect Raw Forensic Telemetry</summary>
                    <pre className="telemetry-raw-code">
                      {JSON.stringify(sig.metadata, null, 2)}
                    </pre>
                  </details>
                )}
              </article>
            ))
          )}
        </section>
      </div>
    </main>
  )
}
