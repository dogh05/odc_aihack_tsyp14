import { useEffect, useState } from 'react'
import { api, f1, grid, n0, Num, pct, Score } from '../lib.jsx'

const DRIVERS = [['contacts_octnov', 'Contacts avec Orange (oct. + nov.)'], ['voice', 'Appels sans échec ni coupure'], ['mo_success', 'Appels émis qui aboutissent']]
const DIAG = [['latency', 'Latence data (RTT)'], ['throughput', 'Débit'], ['retrans', 'Retransmissions TCP'], ['loss', 'Pertes de paquets'], ['web', 'Pages web'],
  ['messaging', 'Messagerie'], ['network', 'Heures chargées du site'], ['incidents', 'Incidents du site']]

export default function Customer({ msisdn, setMsisdn, openClient, notify }) {
  const [q, setQ] = useState(msisdn || '')
  const [d, setD] = useState(null)
  useEffect(() => { setQ(msisdn || ''); if (msisdn) api('/customer/' + encodeURIComponent(msisdn)).then(setD) }, [msisdn])
  const c = d?.customer
  return (<>
    <div className="h1">Vue client : risque, expérience vécue, motif probable et action</div>
    <div className="row" style={{ marginBottom: 14 }}>
      <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Jeton client MSI_…" className="field" style={{ width: 420 }}
        onKeyDown={(e) => e.key === 'Enter' && setMsisdn(q.trim())} />
      <button className="btn primary" onClick={() => setMsisdn(q.trim())}>Rechercher</button>
      <span className="muted">Astuce : cliquez un client dans « Zones et segments » ou demandez « clients à rappeler » à l'agent.</span>
    </div>
    {d?.error && <div className="card">{d.error}</div>}
    {c && <>
      <div className="grid" style={{ gridTemplateColumns: 'repeat(4,1fr)', marginBottom: 14 }}>
        <div className="card"><div className="muted">Score QoE</div><div className="row"><span className="big">{c.qoe_score == null ? 'n.é.' : Math.round(c.qoe_score)}<small> /100</small></span><Score v={c.qoe_score} /></div></div>
        <div className="card"><div className="muted">Risque de churn (T1)</div><span className="big">{pct(c.churn_risk, 1)}</span>
          <div className="muted">percentile {pct(c.risk_pct)}</div></div>
        <div className="card"><div className="muted">Priorité (M10)</div><span className="big">{f1(c.priority)}</span><div className="muted">/100</div></div>
        <div className="card"><div className="muted">Motif probable du prochain contact (T2)</div>
          <div style={{ fontWeight: 700, fontSize: 16, marginTop: 6 }}>{c.likely_reason || 'aucun contact'}</div>
          {c.reason_conf != null && <div className="muted">confiance {pct(c.reason_conf)}</div>}</div>
      </div>
      <div className="card" style={{ borderLeft: '6px solid #ff7900', marginBottom: 14 }}>
        <b>Action recommandée :</b> {c.action}
        <div className="muted">{c.product} · {c.segment} · {c.offer_name || ''} · ancienneté {n0(c.tenure_months)} mois · site
          {' '}<span className="tok">{c.site_code || '—'}</span> ({c.gov}{c.ville ? ', ' + c.ville : ''})</div>
      </div>
      <div className="grid g2">
        <div className="card">
          <h3><Num n={1} /> Ce qui fait le score QoE (formule expliquée)</h3>
          {DRIVERS.map(([k, l]) => { const v = c['note_' + k]; const [bg] = grid(v); return (
            <div key={k} className="row" style={{ margin: '10px 0' }}>
              <span style={{ width: 290 }}>{l} <span className="muted">· poids {d.weights?.[k] ?? '—'} %</span></span>
              <div style={{ width: 220, background: 'var(--line)', height: 16 }}><div style={{ width: `${v ?? 0}%`, background: bg, height: 16 }} /></div>
              <b>{v == null ? 'n.é.' : Math.round(v)}</b></div>) })}
          <div className="muted">note = 100 × (bons + 0,5 × dégradés) / événements · score = moyenne pondérée des notes mesurées.</div>
        </div>
        <div className="card">
          <h3><Num n={2} /> Diagnostics réseau mesurés (hors score)</h3>
          <table><tbody>{DIAG.map(([k, l]) => <tr key={k}><td>{l}</td><td><Score v={c['note_' + k]} label={false} /></td></tr>)}
            <tr><td>Score réseau du site (30 j)</td><td><Score v={d.site?.score_30d} label={false} /> <span className="muted">cause : {d.site?.probable_cause || 'n.é.'}</span></td></tr>
          </tbody></table>
        </div>
      </div>
      {d.contacts?.length > 0 && <div className="card" style={{ marginTop: 14 }}>
        <h3><Num n={3} /> Derniers contacts</h3>
        <table><thead><tr><th>Date</th><th>Motif prédit</th><th>Famille</th><th>Réel (si connu)</th></tr></thead>
          <tbody>{d.contacts.map((k) => <tr key={k.contact_id}><td>{String(k.t).slice(0, 16)}</td><td>{k.label}</td><td>{k.family}</td><td>{k.true_code || '—'}</td></tr>)}</tbody></table>
      </div>}
    </>}
  </>)
}
