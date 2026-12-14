import { useEffect, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { api } from '../lib.jsx'

const STARTERS = [
  ['Réseau', 'Quels sont les 5 sites à réparer en priorité ?'],
  ['Zone', 'Quelle est la situation à Kasserine ?'],
  ['Rétention', 'Quels clients Maxbox rappeler en premier ?'],
  ['Irritants', 'De quoi se plaignent les clients à Sfax ?'],
  ['Synthèse', 'Fais-moi une synthèse nationale en 5 points.'],
  ['Modèles', 'Quelle est la performance des modèles ?'],
]
const TOOL_LABEL = { national_summary: 'vue nationale', governorate: 'gouvernorat', site: 'site', customer: 'client',
  top_customers: 'clients prioritaires', top_sites: 'sites prioritaires', irritants: 'irritants', model_performance: 'performance des modèles' }

// customer and site tokens become links that open the matching screen
const linkify = (t) => String(t || '')
  .replace(/\b(MSI_[A-Z0-9]{4,})\b/g, '[$1](#client:$1)')
  .replace(/\b(Z\d{2}_\d{4})\b/g, '[$1](#site:$1)')

function Answer({ text, openClient, openSite }) {
  return (<ReactMarkdown remarkPlugins={[remarkGfm]} components={{
    a: ({ href = '', children }) => {
      if (href.startsWith('#client:')) return <button className="tokenlink" onClick={() => openClient(href.slice(8))}>{children}</button>
      if (href.startsWith('#site:')) return <button className="tokenlink" onClick={() => openSite(href.slice(6))}>{children}</button>
      return <a href={href} target="_blank" rel="noreferrer">{children}</a>
    },
    table: ({ children }) => <div className="mdtable"><table>{children}</table></div>,
  }}>{linkify(text)}</ReactMarkdown>)
}

const when = (ts) => { const d = new Date(ts * 1000); const today = new Date().toDateString() === d.toDateString()
  return today ? d.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' }) : d.toLocaleDateString('fr-FR', { day: '2-digit', month: 'short' }) }

export default function Agent({ openClient, openSite, notify }) {
  const [list, setList] = useState([])
  const [cid, setCid] = useState(() => localStorage.getItem('cxp-chat') || null)
  const [msgs, setMsgs] = useState([])
  const [q, setQ] = useState('')
  const [busy, setBusy] = useState(false)
  const end = useRef(null)
  const refresh = () => api('/chats').then((l) => { setList(l); return l })
  useEffect(() => { refresh().then((l) => { if (cid && !l.find((c) => c.id === cid)) setCid(null) }) }, [])
  useEffect(() => {
    if (cid) { localStorage.setItem('cxp-chat', cid); api('/chats/' + cid).then((c) => setMsgs(c.messages || [])).catch(() => { setCid(null); setMsgs([]) }) }
    else { localStorage.removeItem('cxp-chat'); setMsgs([]) }
  }, [cid])
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }) }, [msgs, busy])

  const ask = async (text) => {
    text = text.trim()
    if (!text || busy) return
    setMsgs((m) => [...m, { role: 'user', text, ts: Date.now() / 1000 }]); setQ(''); setBusy(true)
    try {
      const r = await api('/agent', { question: text, chat_id: cid })
      setMsgs((m) => [...m, { role: 'assistant', text: r.answer, tools: r.tools, followups: r.followups, ts: Date.now() / 1000 }])
      if (r.chat_id !== cid) setCid(r.chat_id)
      refresh()
    } catch (e) { setMsgs((m) => [...m, { role: 'assistant', text: 'Erreur : ' + e.message, ts: Date.now() / 1000 }]) }
    setBusy(false)
  }
  const remove = async (id) => { await api('/chats/' + id, undefined, 'DELETE'); if (id === cid) setCid(null); refresh() }
  const copy = (t) => navigator.clipboard?.writeText(t).then(() => notify('Réponse copiée'))

  return (<>
    <div className="h1">Agent IA : des réponses chiffrées, calculées et sourcées</div>
    <div className="agentgrid">
      <aside className="card convs">
        <button className="btn primary" style={{ width: '100%' }} onClick={() => setCid(null)}>+ Nouvelle conversation</button>
        <div className="muted" style={{ margin: '10px 0 4px' }}>Historique ({list.length}) — conservé entre sessions</div>
        {list.map((c) => (
          <div key={c.id} className={'conv' + (c.id === cid ? ' on' : '')} onClick={() => setCid(c.id)}>
            <div className="t">{c.title}</div>
            <div className="row" style={{ justifyContent: 'space-between' }}><span className="muted">{when(c.updated)} · {c.n / 2 | 0} q.</span>
              <button className="x" title="Supprimer" onClick={(e) => { e.stopPropagation(); remove(c.id) }}>×</button></div>
          </div>))}
      </aside>
      <section className="card chatcard">
        <div className="muted" style={{ marginBottom: 8 }}>Amazon Nova Lite (Bedrock, Stockholm) · répond uniquement avec les chiffres calculés par nos outils,
          sources citées · les jetons <span className="tok">MSI_…</span> et <span className="tok">Zxx_####</span> sont cliquables.</div>
        <div className="chat">
          {msgs.length === 0 && !busy && <div className="starters">
            <div style={{ fontSize: 18, fontWeight: 700, marginBottom: 10 }}>Que voulez-vous savoir ?</div>
            <div className="startgrid">{STARTERS.map(([k, s]) => <button key={s} onClick={() => ask(s)}><b>{k}</b><span>{s}</span></button>)}</div>
          </div>}
          {msgs.map((m, i) => m.role === 'user'
            ? <div key={i} className="msg user">{m.text}</div>
            : <div key={i} className="msg assistant">
                <Answer text={m.text} openClient={openClient} openSite={openSite} />
                <div className="msgfoot">
                  {m.tools?.length > 0 && <span className="muted">Calculé avec : {m.tools.map((t, j) =>
                    <span key={j} className="toolchip">{TOOL_LABEL[t.tool] || t.tool}{Object.values(t.input || {}).length ? ' · ' + Object.values(t.input).join(', ') : ''}</span>)}</span>}
                  <button className="x" title="Copier" onClick={() => copy(m.text)}>⧉ copier</button>
                </div>
                {i === msgs.length - 1 && m.followups?.length > 0 && <div className="row chips" style={{ marginTop: 8 }}>
                  {m.followups.map((f) => <button key={f} onClick={() => ask(f)}>↳ {f}</button>)}</div>}
              </div>)}
          {busy && <div className="msg assistant typing"><span /><span /><span /> <em className="muted">calcul en cours…</em></div>}
          <div ref={end} />
        </div>
        <div className="row" style={{ marginTop: 10, alignItems: 'stretch' }}>
          <textarea value={q} onChange={(e) => setQ(e.target.value)} rows={2} className="field" style={{ flex: 1, resize: 'vertical' }}
            placeholder="Votre question… (Entrée pour envoyer, Maj+Entrée pour aller à la ligne)"
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); ask(q) } }} />
          <button className="btn primary" onClick={() => ask(q)} disabled={busy || !q.trim()}>Envoyer</button>
        </div>
      </section>
    </div>
  </>)
}
