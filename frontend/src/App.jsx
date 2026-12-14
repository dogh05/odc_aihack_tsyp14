import { useEffect, useState } from 'react'
import { api } from './lib.jsx'
import Executive from './views/Executive.jsx'
import Zones from './views/Zones.jsx'
import Irritants from './views/Irritants.jsx'
import Customer from './views/Customer.jsx'
import Agent from './views/Agent.jsx'

const TABS = [['exec', 'Vue exécutive'], ['zones', 'Zones et segments'], ['irritants', 'Irritants et impacts'],
  ['client', 'Client'], ['agent', 'Agent IA']]
const SEG_LABEL = { PREPAYE: 'Prépayé', HYBRIDE: 'Hybride', POSTPAYE: 'Postpayé', MAXBOX: 'Maxbox' }

export default function App() {
  const [tab, setTab] = useState('zones')
  const [meta, setMeta] = useState(null)
  const [f, setF] = useState({ product: 'all', segment: 'all', usage: 'all' })
  const [client, setClient] = useState('')
  const [toast, setToast] = useState(null)
  useEffect(() => { api('/meta').then(setMeta).catch((e) => setToast('API indisponible : ' + e.message)) }, [])
  useEffect(() => { if (toast) { const t = setTimeout(() => setToast(null), 6000); return () => clearTimeout(t) } }, [toast])
  const openClient = (m) => { setClient(m); setTab('client') }
  const ctx = { f, meta, openClient, notify: setToast }

  return (
    <>
      <div className="top">
        <div className="brand"><span className="sq" /><b>CX PULSE</b><span>pilotage de l'expérience client</span></div>
        <div className="tabs">{TABS.map(([k, l]) => <button key={k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>{l}</button>)}</div>
      </div>
      <div className="filters">
        <span className="pill">Période : nov.–déc. 2026</span>
        <span className="pill">Ligne de produit :
          <select value={f.product} onChange={(e) => setF({ ...f, product: e.target.value })}>
            <option value="all">toutes</option>{meta?.products.map((p) => <option key={p}>{p}</option>)}
          </select></span>
        <span className="pill">Segment :
          <select value={f.segment} onChange={(e) => setF({ ...f, segment: e.target.value })}>
            <option value="all">tous</option>{meta?.segments.filter((s) => s !== '?').map((s) => <option key={s} value={s}>{SEG_LABEL[s] || s}</option>)}
          </select></span>
        <span className="pill">Usage :
          <select value={f.usage} onChange={(e) => setF({ ...f, usage: e.target.value })}>
            <option value="all">tous (score QoE)</option><option value="voix">Voix</option>
            <option value="data">Navigation / data</option><option value="streaming">Streaming vidéo</option>
          </select></span>
        <span className="tag">DONNÉES RÉELLES · JETONS PSEUDONYMISÉS</span>
      </div>
      <main>
        {!meta ? <div className="muted">Chargement des données…</div> : <>
          {tab === 'exec' && <Executive {...ctx} />}
          {tab === 'zones' && <Zones {...ctx} />}
          {tab === 'irritants' && <Irritants {...ctx} />}
          {tab === 'client' && <Customer {...ctx} msisdn={client} setMsisdn={setClient} />}
          {tab === 'agent' && <Agent {...ctx} />}
        </>}
        <div className="foot">CX PULSE · The Heartbeat of Customer Experience — données construites le {meta?.built} ·
          {' '}{meta?.customers?.toLocaleString('fr-FR')} clients · {meta?.sites?.toLocaleString('fr-FR')} sites · fond de carte geoBoundaries (gbOpen), 24 gouvernorats</div>
      </main>
      {toast && <div className="toast">{toast}</div>}
    </>
  )
}
