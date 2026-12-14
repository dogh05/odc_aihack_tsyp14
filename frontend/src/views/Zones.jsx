import { useEffect, useMemo, useState } from 'react'
import { CircleMarker, GeoJSON, MapContainer, Tooltip, useMap } from 'react-leaflet'
import L from 'leaflet'
import { api, f1, grid, n0, Num, pct, qs, Score, SHARE, shareColor } from '../lib.jsx'

// Map layers. One colour function is used by the map, the legend and the table, so they always agree.
// 'share' = absolute grid of the spec; the others = quintiles between governorates (direction-aware).
const QCOL = ['#50be87', '#ffcc00', '#ffb366', '#ff7900', '#cd3c14'] // best -> worst
const LAYERS = {
  share: { label: 'Part de clients sous 65 (grille du cahier des charges)', short: 'Part < 65', key: 'share_below', kind: 'share', fmt: (v) => pct(v) },
  qos: { label: 'Score réseau des sites (QoS /100)', short: 'Réseau /100', key: 'qos_mean', worse: 'low', fmt: (v) => f1(v) },
  complaints: { label: 'Réclamations pour 1 000 clients (2026)', short: 'Récl. /1000', key: 'complaints_per_1000', worse: 'high', fmt: (v) => f1(v) },
  contact: { label: 'Clients ayant contacté Orange en novembre', short: 'Contact nov.', key: 'contact_rate_nov', worse: 'high', fmt: (v) => pct(v, 1) },
  churn: { label: 'Risque de churn moyen (T1)', short: 'Risque churn', key: 'churn_risk_mean', worse: 'high', fmt: (v) => pct(v, 1) },
  qoe: { label: 'Score QoE moyen /100', short: 'QoE /100', key: 'score_mean', worse: 'low', fmt: (v) => f1(v) },
}
const quintiles = (vals) => { const v = vals.filter((x) => x != null).sort((a, b) => a - b); return [0.2, 0.4, 0.6, 0.8].map((q) => v[Math.floor(q * (v.length - 1))]) }
const known = (z) => z && z.gov && z.gov !== 'inconnu' && z.customers > 0
function colorOf(L_, breaks, v) {
  if (v == null) return '#d6d6d6'
  if (L_.kind === 'share') return shareColor(v)
  const rank = breaks.filter((b) => v > b).length // 0 = lowest values
  return QCOL[L_.worse === 'high' ? rank : 4 - rank]
}
const worseFirst = (L_) => (a, b) => (L_.worse === 'low' ? (a[L_.key] ?? 1e9) - (b[L_.key] ?? 1e9) : (b[L_.key] ?? -1) - (a[L_.key] ?? -1))

function Fit({ geo, gov }) {
  const map = useMap()
  useEffect(() => {
    if (!geo?.features?.length) return
    const feats = gov ? geo.features.filter((x) => x.properties.shapeName === gov) : geo.features
    if (feats.length) map.fitBounds(L.geoJSON({ type: 'FeatureCollection', features: feats }).getBounds(), { padding: [10, 10] })
  }, [geo, gov, map])
  return null
}

export default function Zones({ f, meta, openClient, notify, focusSite }) {
  const [geo, setGeo] = useState(null)
  const [zones, setZones] = useState(null)
  const [gov, setGov] = useState(null)
  const [zone, setZone] = useState(null)
  const [site, setSite] = useState(null)
  const [list, setList] = useState(false)
  const [layer, setLayer] = useState('share')
  useEffect(() => { api('/geo').then(setGeo) }, [])
  useEffect(() => { api('/zones' + qs(f)).then(setZones) }, [f])
  useEffect(() => { setZone(null); if (gov) api(`/zone/${encodeURIComponent(gov)}` + qs(f)).then(setZone) }, [gov, f])
  useEffect(() => { setList(false) }, [gov, site])
  const byGov = useMemo(() => Object.fromEntries((zones?.zones || []).map((z) => [z.gov, z])), [zones])
  const openSite = (code) => api(`/site/${code}` + qs({ product: f.product, segment: f.segment })).then(setSite)
  // opened from the agent (click on a site token): go to its governorate, then the site
  useEffect(() => {
    if (!focusSite) return
    api(`/site/${focusSite.code}` + qs({ product: f.product, segment: f.segment })).then((r) => {
      if (r.error) return notify(r.error)
      setGov(r.site.gov); setSite(r)
    })
  }, [focusSite])
  const usageName = { all: 'score QoE', voix: 'voix', data: 'navigation / data', streaming: 'streaming' }[f.usage]

  const L_ = LAYERS[layer]
  const breaks = useMemo(() => quintiles((zones?.zones || []).filter(known).map((z) => z[L_.key])), [zones, L_])
  const fill = (z) => (known(z) ? colorOf(L_, breaks, z[L_.key]) : '#d6d6d6')
  const style = (feat) => {
    const z = byGov[feat.properties.shapeName]
    const sel = gov === feat.properties.shapeName
    return { fillColor: fill(z), fillOpacity: gov && !sel ? 0.35 : 0.9, color: sel ? '#000' : '#fff', weight: sel ? 3 : 1 }
  }
  const onEach = (feat, layer) => {
    const name = feat.properties.shapeName
    layer.on({ click: () => { setGov(name); setSite(null) } })
    layer.bindTooltip(() => {
      const z = byGov[name]
      return z ? `<b>${name}</b><br/>${L_.label} : <b>${L_.fmt(z[L_.key])}</b><br/>${pct(z.share_below)} sous 65 · ${n0(z.impacted)} clients impactés<br/>`
        + `réseau ${f1(z.qos_mean)}/100 · ${f1(z.complaints_per_1000)} réclam./1000 · churn ${pct(z.churn_risk_mean, 1)}` : `<b>${name}</b><br/>non évalué`
    }, { sticky: true })
  }
  const s = site ? { share_below: site.impacted / Math.max(1, site.n_customers) } : zone?.stats || zones?.national
  const title = gov || 'Tunisie'

  return (
    <>
      <div className="h1">La carte nationale montre où se concentrent les clients dégradés, jusqu'au site et au client</div>
      <div className="grid" style={{ gridTemplateColumns: '5fr 7fr' }}>
        <div className="card">
          <div className="crumb"><Num n={3} />
            <button onClick={() => { setGov(null); setSite(null) }}>National</button>
            {gov && <>› <button onClick={() => setSite(null)}><b>{gov}</b></button></>}
            {site && <>› <b>{site.site.site_code}</b></>}
            <span className="muted">— cliquez sur la carte pour descendre d'un niveau</span>
          </div>
          <div className="mapwrap">
            {geo && zones && (
              <MapContainer center={[34, 9.6]} zoom={6} zoomControl scrollWheelZoom style={{ height: '100%' }} attributionControl={false}>
                <GeoJSON key={JSON.stringify(byGov) + gov + layer} data={geo} style={style} onEachFeature={onEach} />
                {zone?.sites?.filter((x) => x.latitude).map((x) => (
                  <CircleMarker key={x.site_code} center={[x.latitude, x.longitude]} radius={5 + Math.min(10, Math.sqrt(x.impacted || 0))}
                    pathOptions={{ color: '#000', weight: 1, fillColor: grid(x.score_30d)[0], fillOpacity: 1 }}
                    eventHandlers={{ click: () => openSite(x.site_code) }}>
                    <Tooltip><b>{x.site_code}</b> · {x.ville}<br />score réseau {f1(x.score_30d)}/100 · {x.impacted} clients &lt; 65<br />cause : {x.probable_cause || 'n.é.'}</Tooltip>
                  </CircleMarker>))}
                <Fit geo={geo} gov={gov} />
              </MapContainer>)}
          </div>
          <div className="legend" style={{ marginTop: 8 }}>
            <div className="row" style={{ marginBottom: 6 }}><b>Couche :</b>
              <select value={layer} onChange={(e) => setLayer(e.target.value)} className="field" style={{ padding: 4 }}>
                {Object.entries(LAYERS).map(([k, l]) => <option key={k} value={k}>{l.label}</option>)}</select></div>
            {L_.kind === 'share' && <>{[...SHARE].reverse().map(([, c, l]) => <div key={l}><i style={{ background: c }} />{l}</div>)}</>}
            {L_.kind !== 'share' && <>{QCOL.map((c, i) => { const j = L_.worse === 'high' ? i : 4 - i; return <div key={c}><i style={{ background: c }} />
              {j === 0 ? `≤ ${L_.fmt(breaks[0])}` : j === 4 ? `> ${L_.fmt(breaks[3])}` : `${L_.fmt(breaks[j - 1])} – ${L_.fmt(breaks[j])}`}</div> })}
              <div className="muted">quintiles entre gouvernorats : vert = les meilleurs, rouge = les plus préoccupants</div></>}
            <div><i style={{ background: '#d6d6d6' }} />Non évalué</div>
            <div className="muted">Points = sites du gouvernorat sélectionné, couleur = score réseau /100 ({usageName} pour les clients).</div>
          </div>
        </div>

        <div className="card">
          <div className="row" style={{ marginBottom: 10 }}>
            <Num n={2} /><span style={{ fontSize: 24, fontWeight: 700 }}>{site ? site.site.site_code : title}</span>
            {s && <span className="badge" style={{ background: shareColor(s.share_below), color: s.share_below >= 0.35 ? '#fff' : '#000' }}>
              {pct(s.share_below)} sous 65</span>}
            <span className="muted">{site ? `${site.site.ville} (${site.site.gov}) · ${site.site.technos || ''}` : `nov.–déc. 2026 · ${usageName}`}</span>
          </div>

          {!site && s && <>
            <div className="grid g4" style={{ gridTemplateColumns: 'repeat(4,1fr)', marginBottom: 14 }}>
              <div className="kpi"><div className="v">{n0(s.evaluated)}</div><div className="l">clients évalués</div></div>
              <div className="kpi"><div className="v">{n0(s.impacted)}</div><div className="l">clients impactés uniques (&lt; 65)</div></div>
              <div className="kpi"><div className="v">{n0(s.critical)}</div><div className="l">alertes critiques (&lt; 50)</div></div>
              <div className="kpi"><div className="v">{pct(s.coverage)}</div><div className="l">couverture (clients mesurés)</div></div>
            </div>
            {!gov && zones && <NationalTable zones={zones.zones} onPick={setGov} L_={L_} breaks={breaks} />}
            {gov && zones && <GovStats z={byGov[gov]} all={zones.zones} L_={L_} breaks={breaks} />}
            {gov && !zone && <div className="muted">Chargement…</div>}
            {gov && zone && <div className="grid g2">
              <div>
                <h3 style={{ fontSize: 14 }}><Num n={5} /> Usages, par clients impactés</h3>
                {(() => { const mx = Math.max(1, ...zone.usages.map((u) => u.impacted)); return zone.usages.map((u) => (
                  <div key={u.key} className="row" style={{ margin: '8px 0' }}>
                    <span style={{ width: 120, fontSize: 13 }}>{u.usage}</span>
                    <div className="bar" style={{ width: `${(150 * u.impacted) / mx}px` }} />
                    <span style={{ fontSize: 13 }}>{n0(u.impacted)}</span>
                    <span className="muted">/ {n0(u.evaluated)} mesurés</span></div>)) })()}
                <div className="muted">Totaux par usage non additifs</div>
                <h3 style={{ fontSize: 14, marginTop: 16 }}>Villes</h3>
                <table><thead><tr><th>Ville</th><th>Clients</th><th>&lt; 65</th></tr></thead><tbody>
                  {zone.villes.slice(0, 6).map((v) => <tr key={v.ville}><td>{v.ville}</td><td>{n0(v.customers)}</td><td>{n0(v.impacted)}</td></tr>)}
                </tbody></table>
              </div>
              <div>
                <h3 style={{ fontSize: 14 }}>Sites les plus dégradés</h3>
                <table><thead><tr><th>Site</th><th>Réseau</th><th>Clients &lt; 65</th><th>Récurrence</th></tr></thead><tbody>
                  {zone.sites.slice(0, 8).map((x) => (
                    <tr key={x.site_code} className="click" onClick={() => openSite(x.site_code)}>
                      <td className="tok">{x.site_code}</td><td><Score v={x.score_30d} label={false} /></td>
                      <td>{n0(x.impacted)}</td><td>{x.recurrence_4w == null ? '—' : `${x.recurrence_4w} sem. / 4`}</td></tr>))}
                </tbody></table>
                <div className="muted" style={{ marginTop: 6 }}>Réseau = score QoS /100 des KPI radio (30 derniers jours) ;
                  récurrence = semaines &lt; 80 parmi les 4 dernières.</div>
              </div>
            </div>}
          </>}

          {site && <SitePanel site={site} openClient={openClient} />}

          <div className="row" style={{ marginTop: 16 }}><Num n={6} />
            <button className="btn" onClick={() => setList(!list)}>Voir les clients pseudonymisés</button>
            <button className="btn" onClick={() => api('/export', { ...f, gov, site: site?.site.site_code })
              .then((r) => notify(`${n0(r.customers)} clients < 65 exportés sur le poste de travail EC2 : ${r.saved_on_workspace}`))}>
              Exporter la population</button>
            <button className="btn primary" onClick={() => {
              const t = site ? `${site.site.site_code} : ${site.site.probable_cause ? 'cause ' + site.site.probable_cause : 'analyse'} — rappel des clients impactés`
                : `Zone ${title} : plan curatif sur les sites les plus dégradés`
              api('/plan', { zone: gov || 'National', text: t }).then(() => notify('Action ajoutée au plan (statut « À valider ») — voir Vue exécutive'))
            }}>Créer une action</button>
          </div>
          {list && <CustomerList f={f} gov={gov} site={site} openClient={openClient} />}
        </div>
      </div>
    </>
  )
}

const COLS = (L_) => [['Évalués', (x) => n0(x.evaluated)], ['< 65', (x) => n0(x.impacted)], ['Part < 65', (x) => pct(x.share_below)],
  ['Score moyen', (x) => <Score v={x.score_mean} label={false} />], ['Réseau', (x) => f1(x.qos_mean)],
  ['Récl./1000', (x) => f1(x.complaints_per_1000)], ['Risque churn', (x) => pct(x.churn_risk_mean, 1)]]
  .filter(([h]) => h !== L_.short && !(L_.key === 'share_below' && h === 'Part < 65') && !(L_.key === 'qos_mean' && h === 'Réseau')
    && !(L_.key === 'complaints_per_1000' && h === 'Récl./1000') && !(L_.key === 'churn_risk_mean' && h === 'Risque churn'))

function LayerBadge({ x, L_, breaks }) {
  const c = colorOf(L_, breaks, x[L_.key])
  return <span className="badge" style={{ background: c, color: c === '#cd3c14' ? '#fff' : '#000' }}>{L_.fmt(x[L_.key])}</span>
}

const norm = (t) => String(t || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()

function NationalTable({ zones, onPick, L_, breaks }) {
  const [q, setQ] = useState('')
  const ranked = zones.filter((x) => known(x) && x.evaluated).sort(worseFirst(L_))
  const z = ranked.filter((x) => norm(x.gov).includes(norm(q)))
  const unknown = zones.find((x) => x.gov === 'inconnu')
  return (<>
    <div className="row" style={{ justifyContent: 'space-between', marginBottom: 6 }}>
      <h3 style={{ fontSize: 14, margin: 0 }}>Gouvernorats classés par : {L_.label.toLowerCase()} <span className="muted">(même couleur que la carte)</span></h3>
      <input className="field" style={{ width: 230, padding: 6 }} placeholder="Rechercher un gouvernorat…" value={q}
        onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && z.length >= 1 && onPick(z[0].gov)} />
    </div>
    <div style={{ maxHeight: 360, overflow: 'auto' }}><table>
      <thead><tr><th>#</th><th>Gouvernorat</th><th>{L_.short}</th>{COLS(L_).map(([h]) => <th key={h}>{h}</th>)}</tr></thead>
      <tbody>{z.map((x) => (
        <tr key={x.gov} className="click" onClick={() => onPick(x.gov)}>
          <td className="muted">{ranked.indexOf(x) + 1}</td><td><b>{x.gov}</b></td><td><LayerBadge x={x} L_={L_} breaks={breaks} /></td>
          {COLS(L_).map(([h, f]) => <td key={h}>{f(x)}</td>)}</tr>))}
        {z.length === 0 && <tr><td colSpan={10} className="muted">Aucun gouvernorat ne correspond à « {q} ».</td></tr>}</tbody>
    </table></div>
    <div className="muted" style={{ marginTop: 6 }}>Tapez un nom puis Entrée pour l'ouvrir · # = rang (1 = le plus préoccupant sur la couche choisie).
      {unknown && ` ${n0(unknown.customers)} clients sans site connu ne sont pas cartographiés.`}</div>
  </>)
}

function GovStats({ z, all, L_, breaks }) {
  if (!z) return null
  const ranked = all.filter((x) => known(x) && x.evaluated).sort(worseFirst(L_))
  const rank = ranked.findIndex((x) => x.gov === z.gov) + 1
  return (<div style={{ marginBottom: 14 }}>
    <h3 style={{ fontSize: 14 }}>Statistiques de {z.gov} <span className="muted">· rang {rank} / {ranked.length} sur « {L_.label.toLowerCase()} »</span></h3>
    <table><thead><tr><th>Gouvernorat</th><th>{L_.short}</th>{COLS(L_).map(([h]) => <th key={h}>{h}</th>)}</tr></thead>
      <tbody><tr style={{ background: 'var(--hover)' }}><td><b>{z.gov}</b></td><td><LayerBadge x={z} L_={L_} breaks={breaks} /></td>
        {COLS(L_).map(([h, f]) => <td key={h}>{f(z)}</td>)}</tr></tbody></table>
  </div>)
}

function SitePanel({ site, openClient }) {
  const s = site.site
  const fam = ['debit', 'accessibilite', 'maintien', 'saturation', 'couverture_radio']
  return (<div className="grid g2">
    <div>
      <div className="grid g2" style={{ marginBottom: 10 }}>
        <div className="kpi"><div className="v"><Score v={s.score_30d} /></div><div className="l">score réseau 30 j (avant : {f1(s.score_prev)})</div></div>
        <div className="kpi"><div className="v">{n0(site.impacted)}</div><div className="l">clients &lt; 65 sur {n0(site.n_customers)}</div></div>
        <div className="kpi"><div className="v">{s.recurrence_4w ?? '—'} / 4</div><div className="l">semaines dégradées</div></div>
        <div className="kpi"><div className="v" style={{ fontSize: 18 }}>{s.probable_cause || 'n.é.'}</div><div className="l">cause probable</div></div>
      </div>
      <h3 style={{ fontSize: 14 }}>KPI « mauvais » par famille (30 j)</h3>
      {fam.map((k) => <div key={k} className="row" style={{ margin: '5px 0', fontSize: 13 }}>
        <span style={{ width: 130 }}>{k.replace('_', ' ')}</span>
        <div className="bar" style={{ width: `${Math.min(200, 1000 * (s['bad_' + k] || 0))}px`, background: '#ff7900' }} />
        <span>{pct(s['bad_' + k], 1)}</span></div>)}
    </div>
    <div>
      <h3 style={{ fontSize: 14 }}>Clients du site (priorité décroissante)</h3>
      <div style={{ maxHeight: 300, overflow: 'auto' }}><table><thead><tr><th>Client</th><th>QoE</th><th>Churn</th></tr></thead><tbody>
        {site.customers.slice(0, 40).map((c) => <tr key={c.msisdn} className="click" onClick={() => openClient(c.msisdn)}>
          <td className="tok">{c.msisdn.slice(0, 16)}…</td><td><Score v={c.qoe_score} label={false} /></td><td>{pct(c.churn_risk, 1)}</td></tr>)}
      </tbody></table></div>
    </div>
  </div>)
}

function CustomerList({ f, gov, site, openClient }) {
  const [d, setD] = useState(null)
  useEffect(() => { if (site) setD({ customers: site.customers }); else api('/actions' + qs({ ...f, gov })).then(setD) }, [f, gov, site])
  if (!d) return null
  return (<div style={{ marginTop: 12, maxHeight: 320, overflow: 'auto' }}><table>
    <thead><tr><th>Client</th><th>Produit</th><th>Site</th><th>QoE</th><th>Risque churn</th><th>Action proposée</th></tr></thead>
    <tbody>{d.customers.slice(0, 100).map((c) => <tr key={c.msisdn} className="click" onClick={() => openClient(c.msisdn)}>
      <td className="tok">{c.msisdn.slice(0, 18)}…</td><td>{c.product}</td><td className="tok">{c.site_code || site?.site.site_code}</td>
      <td><Score v={c.qoe_score} label={false} /></td><td>{pct(c.churn_risk, 1)}</td><td style={{ fontSize: 12 }}>{c.action}</td></tr>)}</tbody>
  </table></div>)
}
