import { Component, useEffect, useState } from 'react'
import { api } from './lib.jsx'
import Executive from './views/Executive.jsx'
import Zones from './views/Zones.jsx'
import Irritants from './views/Irritants.jsx'
import Customer from './views/Customer.jsx'
import Agent from './views/Agent.jsx'
import Login from './views/Login.jsx'

const TABS = [['exec', 'Vue exécutive'], ['zones', 'Zones et segments'], ['irritants', 'Irritants et impacts'],
  ['client', 'Client'], ['agent', 'Agent IA']]
const SEG_LABEL = { PREPAYE: 'Prépayé', HYBRIDE: 'Hybride', POSTPAYE: 'Postpayé', MAXBOX: 'Maxbox' }
const HOME = { direction: 'exec', reseau: 'zones', service_client: 'client', marketing: 'irritants' }

// A crash in one screen shows a message instead of a blank page
class Guard extends Component {
  constructor(p) { super(p); this.state = { err: null } }
  static getDerivedStateFromError(err) { return { err } }
  componentDidUpdate(prev) { if (prev.view !== this.props.view && this.state.err) this.setState({ err: null }) }
  render() {
    if (!this.state.err) return this.props.children
    return <div className="crash"><b>Cet écran a rencontré une erreur.</b><div className="muted" style={{ margin: '8px 0' }}>{String(this.state.err.message || this.state.err)}</div>
      <button className="btn" onClick={() => this.setState({ err: null })}>Réessayer</button></div>
  }
}

export default function App() {
  const [user, setUser] = useState(undefined) // undefined = checking, null = logged out
  const [theme, setTheme] = useState(() => localStorage.getItem('cxp-theme') || 'light')
  const [tab, setTab] = useState('zones')
  const [meta, setMeta] = useState(null)
  const [f, setF] = useState({ product: 'all', segment: 'all', usage: 'all' })
  const [client, setClient] = useState('')
  const [toast, setToast] = useState(null)
  useEffect(() => { document.documentElement.dataset.theme = theme; localStorage.setItem('cxp-theme', theme) }, [theme])
  useEffect(() => {
    api('/me').then(setUser).catch(() => setUser(null))
    const out = () => { setUser(null); setMeta(null) }
    window.addEventListener('cxp-logout', out)
    return () => window.removeEventListener('cxp-logout', out)
  }, [])
  const [focusSite, setFocusSite] = useState(null)
  const key = user ? 'cxp-state-' + user.user : null
  useEffect(() => {
    if (!user) return
    const saved = JSON.parse(localStorage.getItem(key) || 'null')
    setTab(saved?.tab || HOME[user.role] || 'zones')
    if (saved?.f) setF(saved.f)
    if (saved?.client) setClient(saved.client)
    api('/meta').then(setMeta).catch((e) => setToast('API indisponible : ' + e.message))
  }, [user])
  useEffect(() => { if (key && meta) localStorage.setItem(key, JSON.stringify({ tab, f, client })) }, [key, meta, tab, f, client])
  useEffect(() => { if (toast) { const t = setTimeout(() => setToast(null), 6000); return () => clearTimeout(t) } }, [toast])
  if (user === undefined) return null
  if (!user) return <Login onLogin={setUser} theme={theme} setTheme={setTheme} />
  const openClient = (m) => { setClient(m); setTab('client') }
  const openSite = (code) => { setFocusSite({ code, at: Date.now() }); setTab('zones') }
  const logout = () => api('/logout', {}).finally(() => { setUser(null); setMeta(null) })
  const ctx = { f, meta, openClient, openSite, notify: setToast, theme }

  return (
    <>
      <div className="top">
        <div className="brand"><span className="sq" /><b>CX PULSE</b><span>pilotage de l'expérience client</span></div>
        <div className="tabs">{TABS.map(([k, l]) => <button key={k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>{l}</button>)}</div>
        <div className="user">
          <button title="Mode clair / sombre" onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>{theme === 'dark' ? '☀ Clair' : '☾ Sombre'}</button>
          <span>{user.user} · <span style={{ color: '#ff7900' }}>{user.role_label}</span></span>
          <button onClick={logout}>Déconnexion</button>
        </div>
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
        {!meta ? <div className="muted">Chargement des données…</div> : <Guard view={tab}>
          {tab === 'exec' && <Executive {...ctx} />}
          {tab === 'zones' && <Zones {...ctx} focusSite={focusSite} />}
          {tab === 'irritants' && <Irritants {...ctx} />}
          {tab === 'client' && <Customer {...ctx} msisdn={client} setMsisdn={setClient} />}
          {tab === 'agent' && <Agent {...ctx} />}
        </Guard>}
        <div className="foot">CX PULSE · The Heartbeat of Customer Experience — données construites le {meta?.built} ·
          {' '}{meta?.customers?.toLocaleString('fr-FR')} clients · {meta?.sites?.toLocaleString('fr-FR')} sites · fond de carte geoBoundaries (gbOpen), 24 gouvernorats · version {meta?.version}</div>
      </main>
      {toast && <div className="toast">{toast}</div>}
    </>
  )
}
