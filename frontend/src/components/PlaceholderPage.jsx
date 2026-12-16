import { ArrowRight, Sparkles } from 'lucide-react'
import { Link } from 'react-router-dom'

export default function PlaceholderPage({ page }) {
  const Icon = page.icon
  return (
    <div className="placeholder-page">
      <div className="placeholder-intro">
        <div className="eyebrow"><span className="live-dot" /> LIFECYCLE WORKSPACE</div>
        <h2>{page.label}</h2>
        <p>{page.description}</p>
      </div>
      <section className="placeholder-card panel">
        <div className="placeholder-art">
          <div className="placeholder-art-ring placeholder-art-ring--outer" />
          <div className="placeholder-art-ring placeholder-art-ring--inner" />
          <div className="placeholder-art-icon"><Icon size={29} strokeWidth={1.65} /></div>
          <span className="placeholder-sparkle"><Sparkles size={16} /></span>
        </div>
        <span className="coming-soon-pill">NOT CONFIGURED</span>
        <h3>{page.label} are not configured</h3>
        <p>This section has no configuration API in the current platform. No settings are being simulated or saved here.</p>
        <Link to="/" className="placeholder-link">Back to overview <ArrowRight size={15} /></Link>
      </section>
      <div className="placeholder-footnote"><span className="online-dot" />No changes have been applied.</div>
    </div>
  )
}
