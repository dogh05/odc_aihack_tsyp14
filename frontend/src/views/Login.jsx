import { useState } from 'react'
import { api } from '../lib.jsx'

export default function Login({ onLogin, theme, setTheme }) {
  const [u, setU] = useState('')
  const [p, setP] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setErr('')
    try { onLogin(await api('/login', { username: u, password: p })) } catch { setErr('Identifiant ou mot de passe incorrect.') }
    setBusy(false)
  }
  return (
    <div className="login">
      <form className="box" onSubmit={submit}>
        <div className="row" style={{ justifyContent: 'space-between' }}>
          <div className="row"><span style={{ width: 22, height: 22, background: '#ff7900', display: 'inline-block' }} /><b style={{ color: '#ff7900' }}>CX PULSE</b></div>
          <button type="button" className="btn" style={{ padding: '3px 8px', fontSize: 12 }} onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>{theme === 'dark' ? '☀' : '☾'}</button>
        </div>
        <h1>Pilotage de l'expérience client</h1>
        <div className="muted">Accès réservé aux équipes Orange Tunisie (direction, réseau, service client, marketing).</div>
        <label>Identifiant</label><input className="field" value={u} onChange={(e) => setU(e.target.value)} autoFocus autoComplete="username" />
        <label>Mot de passe</label><input className="field" type="password" value={p} onChange={(e) => setP(e.target.value)} autoComplete="current-password" />
        <button className="btn primary" style={{ width: '100%', marginTop: 18 }} disabled={busy || !u || !p}>{busy ? 'Connexion…' : 'Se connecter'}</button>
        {err && <div className="err">{err}</div>}
        <div className="foot">Données pseudonymisées · les clients sont affichés par jeton (MSI_…) · session de 12 h</div>
      </form>
    </div>
  )
}
