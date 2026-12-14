import { useEffect, useMemo, useState } from 'react'
import { CartesianGrid, ComposedChart, Legend, Line, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, f1, grid, ink, Loading, n0, Num, pct, qs, Score } from '../lib.jsx'

const SEG = { PREPAYE: 'Prépayé', HYBRIDE: 'Hybride', POSTPAYE: 'Postpayé', MAXBOX: 'Maxbox' }

export default function Executive({ f, theme }) {
  const [d, setD] = useState(null)
  useEffect(() => { setD(null); api('/executive' + qs({ product: f.product, segment: f.segment })).then(setD) }, [f.product, f.segment])
  const chart = useMemo(() => {
    if (!d) return []
    const rows = d.series.map((r) => ({ date: String(r.date).slice(0, 10), '4G': r['4g'], '5G': r['5g'] }))
    const fc = d.forecast?.forecast || {}
    const extra = (fc['4g'] || []).map((p, i) => ({ date: p.week, 'prévision 4G': p.score, 'prévision 5G': fc['5g']?.[i]?.score }))
    if (rows.length && extra.length) { rows[rows.length - 1]['prévision 4G'] = rows[rows.length - 1]['4G']; rows[rows.length - 1]['prévision 5G'] = rows[rows.length - 1]['5G'] }
    return [...rows, ...extra]
  }, [d])
  if (!d) return <Loading />
  const k = d.kpis
  const dates = chart.map((r) => r.date)
  const inRange = (x) => x >= dates[0] && x <= dates[dates.length - 1]
  const clamp = (x) => (x < dates[0] ? dates[0] : x > dates[dates.length - 1] ? dates[dates.length - 1] : x)

  return (<>
    <div className="h1">Le tableau de bord exécutif relie scores, tendances et prédictions à un plan d'action priorisé</div>
    <div className="card" style={{ marginBottom: 14 }}>
      <h3><Num n={1} /> Scores par usage</h3>
      <div className="grid g5">{d.cards.map((c) => { const [bg, label, fg] = grid(c.score); return (
        <div key={c.key} className="kpi" style={{ background: 'var(--surface)' }}>
          <div className="row" style={{ justifyContent: 'space-between' }}><b style={{ fontSize: 14 }}>{c.label}</b></div>
          <div className="row" style={{ margin: '8px 0' }}>
            <span className="big">{c.score == null ? 'n.é.' : Math.round(c.score)}<small> /100</small></span>
            <span className="badge" style={{ background: bg, color: fg }}>{label}</span></div>
          <div className="muted">{pct(c.share_below)} sous 65 · couverture {pct(c.coverage)}</div>
        </div>) })}</div>
    </div>

    <div className="grid" style={{ gridTemplateColumns: '5fr 7fr', marginBottom: 14 }}>
      <div className="card">
        <h3><Num n={2} /> Score par ligne de produit et usage</h3>
        <table><thead><tr><th></th><th>Voix</th><th>Data</th><th>Streaming</th><th>Accès réseau</th><th>Clients</th></tr></thead>
          <tbody>{d.matrix.filter((r) => r.segment !== '?').map((r) => (
            <tr key={r.segment}><td><b>{SEG[r.segment] || r.segment}</b></td>
              {['voix', 'data', 'streaming', 'acces'].map((u) => { const [bg, , fg] = grid(r[u]); return (
                <td key={u} style={{ background: bg, color: fg, textAlign: 'center', fontWeight: 700, border: '2px solid var(--surface)' }}>{r[u] == null ? 'n.é.' : Math.round(r[u])}</td>) })}
              <td className="muted">{n0(r.customers)}</td></tr>))}</tbody></table>
        <div className="muted" style={{ marginTop: 6 }}>n.é. : usage non observé pour cette ligne (moins de 5 % de clients mesurés).
          Accès réseau = score QoS du site de rattachement.</div>
      </div>
      <div className="card">
        <h3><Num n={3} /> Score réseau national (KPI radio, quotidien) <span className="orange">et prévision 4 semaines</span></h3>
        <ResponsiveContainer width="100%" height={260}>
          <ComposedChart data={chart} margin={{ left: -10, right: 10 }}>
            <CartesianGrid stroke={theme === 'dark' ? '#333' : '#eee'} vertical={false} />
            <XAxis dataKey="date" tick={{ fontSize: 11 }} minTickGap={50} tickFormatter={(v) => v.slice(5)} />
            <YAxis domain={['auto', 100]} tick={{ fontSize: 11 }} />
            <Tooltip formatter={(v) => f1(v)} contentStyle={{ background: 'var(--surface)', border: '1px solid var(--line2)' }} />
            <Legend wrapperStyle={{ fontSize: 12 }} />
            {d.events.filter((e) => e.type !== 'incident' && (inRange(e.start) || inRange(e.end))).map((e) => (
              <ReferenceArea key={e.label} x1={clamp(e.start)} x2={clamp(e.end)} fill="#ffcc00" fillOpacity={0.25} ifOverflow="extendDomain"
                label={{ value: e.label, position: 'insideTop', fontSize: 10 }} />))}
            {d.events.filter((e) => e.type === 'incident' && inRange(e.start)).slice(0, 6).map((e, i) => (
              <ReferenceLine key={i} x={e.start} stroke="#cd3c14" strokeDasharray="2 2" />))}
            <ReferenceLine y={80} stroke="#ff7900" strokeDasharray="4 3" label={{ value: 'seuil 80', fontSize: 10, position: 'right' }} />
            <Line type="monotone" dataKey="4G" stroke={ink(theme)} dot={false} strokeWidth={1.6} />
            <Line type="monotone" dataKey="5G" stroke="#8f8f8f" dot={false} strokeWidth={1.2} />
            <Line type="monotone" dataKey="prévision 4G" stroke="#ff7900" strokeDasharray="5 4" dot={{ r: 3 }} />
            <Line type="monotone" dataKey="prévision 5G" stroke="#ffb066" strokeDasharray="5 4" dot={{ r: 2 }} />
          </ComposedChart>
        </ResponsiveContainer>
        <div className="muted">Bandes jaunes : événements calendaires (dates approx.) · traits rouges : incidents critiques ·
          prévision : {d.forecast?.method || 'tendance linéaire'}. Association ≠ causalité.</div>
      </div>
    </div>

    <div className="grid" style={{ gridTemplateColumns: '8fr 4fr' }}>
      <div className="card">
        <h3><Num n={4} /> Plan d'action priorisé <span className="muted">règle : {d.rule}</span></h3>
        <table><thead><tr><th>#</th><th>Zone</th><th>Impactés</th><th>Score</th><th>Récurrence</th><th>Sites</th><th>Action proposée</th><th>Statut</th></tr></thead>
          <tbody>{d.plan.map((p, i) => (
            <tr key={i}><td>{i + 1}</td><td><b>{p.gov}</b></td><td>{n0(p.impacted)}</td><td>{p.score == null ? '—' : <Score v={p.score} label={false} />}</td>
              <td>{p.recurrence == null ? '—' : `${p.recurrence} sem. / 4`}</td><td className="tok">{p.sites}</td><td>{p.action}</td>
              <td className="orange"><b>{p.status}</b></td></tr>))}</tbody></table>
      </div>
      <div className="card">
        <h3><Num n={5} /> KPI CX prédictifs</h3>
        <table><tbody>
          <tr><td>Churn prédit (moyenne des risques)</td><td><b>{pct(k.churn_predicted, 1)}</b></td><td><span className="badge" style={{ background: '#ffcc00' }}>obs. oct. {pct(k.churn_observed_oct, 1)}</span></td></tr>
          <tr><td>Modèle churn · PR-AUC (octobre, jamais vu)</td><td><b>{f1(100 * (k.churn_pr_auc || 0))} %</b></td><td><span className="badge" style={{ background: '#ffcc00' }}>ROC-AUC {k.churn_roc_auc?.toFixed(2)}</span></td></tr>
          <tr><td>Motif de contact · F1 pondéré</td><td><b>{k.typology_f1 == null ? '—' : k.typology_f1.toFixed(3)}</b></td><td className="muted">validation croisée</td></tr>
          <tr><td>Score QoE ↔ churn novembre</td><td><b>{k.qoe_corr_churn ?? '—'}</b></td><td className="muted">Pearson, leaderboard</td></tr>
          <tr><td>Clients ayant contacté (nov.)</td><td><b>{f1(k.contacts_per_1000)} ‰</b></td><td className="muted">{n0(k.multi_contacts)} multi-contacts</td></tr>
        </tbody></table>
        <div className="muted" style={{ marginTop: 8 }}>Chaque modèle publie sa performance sur une période de test ; aucune prévision n'est présentée comme certaine.</div>
      </div>
    </div>
  </>)
}
