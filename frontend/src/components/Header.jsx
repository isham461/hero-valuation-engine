import React from 'react';
import { Building2 } from 'lucide-react';
export default function Header({ apiStatus, activeModel, setActiveModel }) {
  return <header className="site-header"><div className="header-inner">
    <div className="brand"><span className="brand-icon"><Building2 size={23}/></span><div><strong>HERO<span className="brand-light"> / Property intelligence</span></strong><small>VALUE WITH CONTEXT</small></div></div>
    <div className="header-actions"><select aria-label="Valuation model" value={activeModel} onChange={e=>setActiveModel(e.target.value)}><option value="v1">Benchmark model</option><option value="v2">Locality rate model</option><option value="v3">Calibrated model · experimental</option></select><span className={`connection ${apiStatus}`}><i/>{apiStatus === 'healthy' ? 'Connected' : apiStatus === 'offline' ? 'Offline' : 'Connecting'}</span></div>
  </div></header>;
}
