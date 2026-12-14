import { useEffect, useRef, useState } from 'react'
import { api } from '../lib.jsx'

const SUGGEST = ['Quels sont les 5 sites à réparer en priorité ?', 'Quelle est la situation à Kasserine ?',
  'Quels clients Maxbox rappeler en premier ?', 'De quoi se plaignent les clients à Sfax ?', 'Quelle est la performance des modèles ?']

export default function Agent() {
  const [chat, setChat] = useState([])
  const [q, setQ] = useState('')
  const [busy, setBusy] = useState(false)
  const end = useRef(null)
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth' }) }, [chat, busy])  // braces: return nothing
  const ask = async (text) => {
    if (!text.trim() || busy) return
    const history = chat.map(({ role, text }) => ({ role, text }))
    setChat((c) => [...c, { role: 'user', text }]); setQ(''); setBusy(true)
    try {
      const r = await api('/agent', { question: text, history })
      setChat((c) => [...c, { role: 'assistant', text: r.answer, tools: r.tools }])
    } catch (e) { setChat((c) => [...c, { role: 'assistant', text: 'Erreur : ' + e.message }]) }
    setBusy(false)
  }
  return (<>
    <div className="h1">Agent IA : des réponses chiffrées, calculées et sourcées</div>
    <div className="card">
      <div className="muted" style={{ marginBottom: 8 }}>Amazon Nova Lite (Bedrock, Stockholm) — l'agent ne répond qu'avec les chiffres
        renvoyés par nos outils de calcul, et cite leur source. Les clients restent des jetons pseudonymisés.</div>
      <div className="chat">
        {chat.length === 0 && <div className="muted">Posez une question ou choisissez une suggestion ci-dessous.</div>}
        {chat.map((m, i) => (<div key={i} className={'msg ' + m.role}>{String(m.text ?? '')}
          {m.tools?.length > 0 && <div className="muted" style={{ marginTop: 6 }}>Outils : {m.tools.map((t) => t.tool + '(' + Object.values(t.input || {}).join(', ') + ')').join(' · ')}</div>}
        </div>))}
        {busy && <div className="msg assistant">Calcul en cours…</div>}
        <div ref={end} />
      </div>
      <div className="row chips" style={{ margin: '10px 0' }}>{SUGGEST.map((s) => <button key={s} onClick={() => ask(s)}>{s}</button>)}</div>
      <div className="row">
        <input value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && ask(q)}
          placeholder="Votre question…" className="field" style={{ flex: 1 }} />
        <button className="btn primary" onClick={() => ask(q)} disabled={busy}>Envoyer</button>
      </div>
    </div>
  </>)
}
