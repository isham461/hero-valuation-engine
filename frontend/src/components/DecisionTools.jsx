import React, { useState } from 'react';
import { Download, ArrowUpRight } from 'lucide-react';
export default function DecisionTools({ valuation, input }) {
  const [asking, setAsking] = useState('');
  if (!valuation) return null;
  const delta = asking > 0 ? (Number(asking) / valuation.price_lakhs - 1) * 100 : null;
  function download() {
    const report = {
      generated_at: new Date().toISOString(),
      data_vintage: '2023 listing asking prices',
      input,
      valuation,
      asking_price_lakhs: delta !== null ? Number(asking) : null,
      asking_vs_estimate_pct: delta !== null ? Number(delta.toFixed(1)) : null,
    };
    const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], {type:'application/json'}));
    const a = document.createElement('a'); a.href=url; a.download='property-valuation.json'; a.click(); URL.revokeObjectURL(url);
  }
  return <section className="decision-tools"><div><div className="eyebrow">YOUR NEXT STEP</div><h3>Put the estimate to work.</h3><p>Compare a quoted price and save the evidence for your review.</p></div><div className="asking-row"><label htmlFor="asking">Asking price <span>₹ lakh</span></label><input id="asking" type="number" min="0" value={asking} onChange={e=>setAsking(e.target.value)} placeholder="e.g. 180"/>{delta !== null && <p aria-live="polite"><ArrowUpRight size={15}/> {Math.abs(delta).toFixed(1)}% {delta >= 0 ? 'above' : 'below'} the estimate</p>}</div><button onClick={download}><Download size={16}/> Download report</button></section>;
}
