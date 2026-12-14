import { useEffect, useState } from 'react'
import { Bar, BarChart, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, f1, ink, Loading, n0, Num, pct, qs } from '../lib.jsx'

const FAM_COL = { technique: '#000', commerciale: '#ff7900', 'résiliation': '#cd3c14', autre: '#8f8f8f' }

export default function Irritants({ f, meta, theme }) {
  const [gov, setGov] = useState('')
  const [d, setD] = useState(null)
  useEffect(() => { setD(null); api('/irritants' + qs({ product: f.product, segment: f.segment, gov })).then(setD) }, [f.product, f.segment, gov])
  if (!d) return <Loading />
  if (d.error) return <div className="card">{d.error}</div>
  return (<>
    <div className="h1">Irritants et impacts : de quoi les clients se plaignent, où, et ce que cela coûte en churn</div>
    <div className="row" style={{ marginBottom: 12 }}>
      <span className="pill">Gouvernorat :
        <select value={gov} onChange={(e) => setGov(e.target.value)}><option value="">tous</option>
          {meta.governorates.map((g) => <option key={g}>{g}</option>)}</select></span>
      <span className="muted">{n0(d.contacts)} contacts analysés · {n0(d.multi_contact_customers)} clients multi-réclamants ·
        motifs prédits par le modèle T2 {d.model_accuracy_oof != null && `(exactitude hors échantillon ${pct(d.model_accuracy_oof)})`}</span>
    </div>
    <div className="grid g3">
      <div className="card">
        <h3><Num n={1} /> Familles de contact</h3>
        <ResponsiveContainer width="100%" height={220}>
          <BarChart data={d.families} layout="vertical" margin={{ left: 20 }}>
            <XAxis type="number" tick={{ fontSize: 11 }} /><YAxis type="category" dataKey="family" tick={{ fontSize: 12 }} width={90} />
            <Tooltip contentStyle={{ background: 'var(--surface)' }} /><Bar dataKey="contacts">{d.families.map((x) => <Cell key={x.family} fill={x.family === 'technique' ? ink(theme) : FAM_COL[x.family] || '#8f8f8f'} />)}</Bar>
          </BarChart></ResponsiveContainer>
      </div>
      <div className="card">
        <h3><Num n={2} /> Principaux motifs</h3>
        <table><thead><tr><th>Motif (typologie)</th><th>Contacts</th></tr></thead><tbody>
          {d.top_reasons.map((r) => <tr key={r.label}><td>{r.label}</td><td>{n0(r.contacts)}</td></tr>)}</tbody></table>
      </div>
      <div className="card">
        <h3><Num n={3} /> Contacts pour 1 000 clients</h3>
        <div style={{ maxHeight: 240, overflow: 'auto' }}><table><tbody>
          {d.per_1000_by_gov.map((r) => { const mx = d.per_1000_by_gov[0]?.per_1000 || 1; return (
            <tr key={r.gov}><td style={{ width: 110 }}>{r.gov}</td>
              <td><div className="bar" style={{ width: `${(140 * r.per_1000) / mx}px`, background: '#ff7900' }} /></td><td>{f1(r.per_1000)}</td></tr>) })}
        </tbody></table></div>
      </div>
    </div>
    <div className="card" style={{ marginTop: 14 }}>
      <h3><Num n={4} /> Impact : plus l'expérience est dégradée, plus le risque de départ est élevé</h3>
      <table><thead><tr><th>Tranche de score QoE</th><th>Clients</th><th>Risque churn moyen (T1)</th><th>Ont contacté Orange en nov.</th></tr></thead>
        <tbody>{d.impact.map((r) => <tr key={r.band}><td><b>{r.band}</b></td><td>{n0(r.customers)}</td>
          <td><div className="row"><div className="bar" style={{ width: `${Math.min(260, 2600 * (r.churn_risk || 0))}px`, background: '#cd3c14' }} />{pct(r.churn_risk, 2)}</div></td>
          <td>{pct(r.contacted, 1)}</td></tr>)}</tbody></table>
      <div className="muted" style={{ marginTop: 6 }}>Source : {d.source}. Association ≠ causalité.</div>
    </div>
  </>)
}
