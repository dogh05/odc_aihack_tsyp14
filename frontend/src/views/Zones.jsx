import { useEffect, useMemo, useState } from 'react'
import { CircleMarker, GeoJSON, MapContainer, Tooltip, useMap } from 'react-leaflet'
import L from 'leaflet'
import { api, f1, grid, n0, Num, pct, qs, Score, SHARE, shareColor } from '../lib.jsx'

// Map layers: the spec's absolute grid, or quintiles when the values are close (so the zones stay comparable)
const QCOL = ['#50be87', '#ffcc00', '#ffb366', '#ff7900', '#cd3c14']
const LAYERS = {
  qos: { label: 'Score réseau des sites (QoS /100)', key: 'qos_mean', kind: 'grid', fmt: (v) => f1(v) },
  share: { label: 'Part de clients sous 65 (grille du cahier des charges)', key: 'share_below', kind: 'share', fmt: (v) => pct(v) },
  complaints: { label: 'Réclamations pour 1 000 clients (2026)', key: 'complaints_per_1000', kind: 'quintile', fmt: (v) => f1(v) },
  contact: { label: 'Clients ayant contacté Orange en novembre', key: 'contact_rate_nov', kind: 'quintile', fmt: (v) => pct(v, 1) },
  churn: { label: 'Risque de churn moyen (T1)', key: 'churn_risk_mean', kind: 'quintile', fmt: (v) => pct(v, 1) },
  qoe: { label: 'Score QoE moyen /100', key: 'score_mean', kind: 'grid', fmt: (v) => f1(v) },
}
const quintiles = (vals) => { const v = vals.filter((x) => x != null).sort((a, b) => a - b); return [0.2, 0.4, 0.6, 0.8].map((q) => v[Math.floor(q * (v.length - 1))]) }
const qcolor = (v, br) => (v == null ? '#d6d6d6' : QCOL[br.filter((b) => v > b).length])

function Fit({ geo, gov }) {
  const map = useMap()
  useEffect(() => {
    if (!geo?.features?.length) return
    const feats = gov ? geo.features.filter((x) => x.properties.shapeName === gov) : geo.features
    if (feats.length) map.fitBounds(L.geoJSON({ type: 'FeatureCollection', features: feats }).getBounds(), { padding: [10, 10] })
  }, [geo, gov, map])
  return null
}

export default function Zones({ f, meta, openClient, notify }) {
  const [geo, setGeo] = useState(null)
  const [zones, setZones] = useState(null)
  const [gov, setGov] = useState(null)
  const [zone, setZone] = useState(null)
  const [site, setSite] = useState(null)
  const [list, setList] = useState(false)
  const [layer, setLayer] = useState('qos')
  useEffect(() => { api('/geo').then(setGeo) }, [])
  useEffect(() => { api('/zones' + qs(f)).then(setZones) }, [f])
  useEffect(() => { setZone(null); if (gov) api(`/zone/${encodeURIComponent(gov)}` + qs(f)).then(setZone) }, [gov, f])
  useEffect(() => { setList(false) }, [gov, site])
  const byGov = useMemo(() => Object.fromEntries((zones?.zones || []).map((z) => [z.gov, z])), [zones])
  const openSite = (code) => api(`/site/${code}` + qs({ product: f.product, segment: f.segment })).then(setSite)
  const usageName = { all: 'score QoE', voix: 'voix', data: 'navigation / data', streaming: 'streaming' }[f.usage]

  const L_ = LAYERS[layer]
  const breaks = useMemo(() => quintiles((zones?.zones || []).map((z) => z[L_.key])), [zones, L_])
  const fill = (z) => {
    const v = z?.[L_.key]
    if (v == null || !z.customers) return '#d6d6d6'
    return L_.kind === 'grid' ? grid(v)[0] : L_.kind === 'share' ? shareColor(v) : qcolor(v, breaks)
  }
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
            {L_.kind === 'grid' && <>{[[90, 'Très bonne ≥ 90'], [80, 'Satisfaisante 80–90'], [65, 'Dégradée 65–80'], [50, 'Fort. dégradée 50–65'], [0, 'Critique < 50']]
              .map(([t, l]) => <div key={l}><i style={{ background: grid(t)[0] }} />{l}</div>)}</>}
            {L_.kind === 'quintile' && <>{QCOL.map((c, i) => <div key={c}><i style={{ background: c }} />
              {i === 0 ? `≤ ${L_.fmt(breaks[0])}` : i === 4 ? `> ${L_.fmt(breaks[3])}` : `${L_.fmt(breaks[i - 1])} – ${L_.fmt(breaks[i])}`}</div>)}
              <div className="muted">quintiles entre gouvernorats (plus foncé = plus préoccupant)</div></>}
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
            {!gov && zones && <NationalTable zones={zones.zones} onPick={setGov} />}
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

function NationalTable({ zones, onPick }) {
  const z = [...zones].filter((x) => x.evaluated).sort((a, b) => b.share_below - a.share_below)
  return (<>
    <h3 style={{ fontSize: 14 }}>Gouvernorats classés par part de clients sous 65</h3>
    <div style={{ maxHeight: 360, overflow: 'auto' }}><table>
      <thead><tr><th>Gouvernorat</th><th>Évalués</th><th>&lt; 65</th><th>Part</th><th>Score moyen</th><th>Risque churn</th></tr></thead>
      <tbody>{z.map((x) => (
        <tr key={x.gov} className="click" onClick={() => onPick(x.gov)}>
          <td><b>{x.gov}</b></td><td>{n0(x.evaluated)}</td><td>{n0(x.impacted)}</td>
          <td><span className="badge" style={{ background: shareColor(x.share_below) }}>{pct(x.share_below)}</span></td>
          <td><Score v={x.score_mean} label={false} /></td><td>{pct(x.churn_risk_mean, 1)}</td></tr>))}</tbody>
    </table></div></>)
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
