import { IntelligenceEnginePanel } from '../components/IntelligenceEnginePanel'

export function IntelligencePage() {
  return (
    <div className="page-stack">
      <div className="page-heading">
        <div>
          <div className="eyebrow">EXTRACTION, DECODING &amp; CORRELATION ENGINE</div>
          <h1>Intelligence Engine</h1>
          <p>Universal ingestion, semantic role classification, multi-layer decoding, URL refanging, historical diffs, and immutable provenance.</p>
        </div>
      </div>
      <IntelligenceEnginePanel />
    </div>
  )
}
