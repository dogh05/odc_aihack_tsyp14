// Shared helpers: API calls, formats and the colour grids of the spec.
export const api = async (path, body, method) => {
  const opt = method ? { method } : body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : undefined
  const r = await fetch('/api' + path, opt)
  if (r.status === 401 && path !== '/login') { window.dispatchEvent(new Event('cxp-logout')); throw new Error('session expirée') }
  if (!r.ok) throw new Error(`${r.status} ${path}`)
  return r.json()
}
export const qs = (o) => '?' + new URLSearchParams(Object.fromEntries(Object.entries(o).filter(([, v]) => v != null && v !== ''))).toString()

// Grille du score /100 (seuil d'action < 65)
export const GRID = [
  [90, '#238636', 'Très bonne', '#fff'], [80, '#50be87', 'Satisfaisante', '#000'], [65, '#ffcc00', 'Dégradée', '#000'],
  [50, '#ff7900', 'Fort. dégradée', '#000'], [-1, '#cd3c14', 'Critique', '#fff'],
]
export const grid = (s) => (s == null ? ['#d6d6d6', 'n.é.', '#000'] : (() => { const g = GRID.find(([t]) => s >= t); return [g[1], g[2], g[3]] })())
// Carte : part de clients sous 65
export const SHARE = [[0.35, '#cd3c14', '≥ 35 %'], [0.2, '#ff7900', '20–35 %'], [0.1, '#ffcc00', '10–20 %'], [-1, '#50be87', '< 10 %']]
export const shareColor = (v) => (v == null ? '#d6d6d6' : SHARE.find(([t]) => v >= t)[1])

export const pct = (v, d = 0) => (v == null ? 'n.é.' : `${(100 * v).toFixed(d)} %`)
export const n0 = (v) => (v == null ? '—' : Math.round(v).toLocaleString('fr-FR'))
export const f1 = (v) => (v == null ? 'n.é.' : Number(v).toFixed(1))

export function Score({ v, label = true }) {
  const [bg, txt, fg] = grid(v)
  return <span className="badge" style={{ background: bg, color: fg }}>{v == null ? 'n.é.' : Math.round(v)}{label && v != null ? ` · ${txt}` : ''}</span>
}
export function Num({ n }) { return <span className="num">{n}</span> }
export function Loading() { return <div className="muted">Chargement…</div> }

// line colour that stays visible in light and dark mode
export const ink = (theme) => (theme === 'dark' ? '#f2f2f2' : '#000')
