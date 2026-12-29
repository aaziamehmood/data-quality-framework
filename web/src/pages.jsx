import { useEffect, useState } from 'react'
import { Card, Chart, Load, Stat, Table, Tag, bar, cap, compact, dec, int, line, pct, smart, useApi, when } from './ui.jsx'

const ORDER = ['completeness', 'validity', 'consistency', 'uniqueness', 'referential']
const N = (t) => ({ t, num: 1 })
const score = (list, phase, d) => list.find((x) => x.phase === phase && x.dimension === d)?.score

export function Overview() {
  const state = useApi('overview')
  return <Load state={state}>{({ datasets, runs }) => {
    if (!datasets.length) return <div className="card empty">No finished runs yet. Run the batch pipeline first.</div>
    const sum = (k) => datasets.reduce((a, d) => a + d.run[k], 0)
    const share = (k) => `${pct((100 * sum(k)) / sum('rows_in'))} of all records`
    return <>
      <div className="grid g4">
        <Stat k="Records checked" v={int(sum('rows_in'))} n={`${datasets.length} datasets, latest batch runs`} />
        <Stat k="Clean records" v={int(sum('rows_clean'))} n={share('rows_clean')} />
        <Stat k="Quarantined records" v={int(sum('rows_quarantined'))} n={share('rows_quarantined')} />
        <Stat k="Flagged but kept" v={int(sum('rows_warned'))} n="Failed a warning rule only" />
      </div>
      <div className="grid g2">{datasets.map((d) => (
        <Card key={d.name} title={d.title} sub={`Last run ${when(d.run.finished_at)}, ${dec(d.run.duration_s / 60, 1)} minutes`}>
          <div className="scores">
            <div><div className="lab">Score before</div><div className="big">{dec(d.run.score_before)}</div></div>
            <div><div className="lab">Score after</div><div className="big">{dec(d.run.score_after)}</div></div>
            <div><div className="lab">Records removed</div><div className="big">{pct((100 * d.run.rows_quarantined) / d.run.rows_in, 1)}</div></div>
          </div>
          {ORDER.map((x) => {
            const v = score(d.dimensions, 'before', x)
            return v != null && <div className="meter" key={x}>
              <div className="row"><span>{cap(x)}</span><span>{pct(v)} before</span></div>
              <div className="track"><div className="fill" style={{ width: `${v}%` }} /></div>
            </div>
          })}
        </Card>
      ))}</div>
      <div className="grid g2">{datasets.map((d) => (
        <Card key={d.name} title={`Most common problems: ${d.title}`} sub="Failed records per rule in the raw data">
          <Chart label={`Most failed rules in ${d.title}`} height={270} deps={[d]} build={(c) => {
            const r = [...d.top_rules].reverse()
            return {
              grid: { right: 70 }, xAxis: { type: 'value', axisLabel: { formatter: compact } },
              yAxis: { type: 'category', data: r.map((x) => x.description), axisLabel: { width: 210, overflow: 'break', color: c.text } },
              tooltip: { valueFormatter: int },
              series: [bar('Failed records', r.map((x) => x.failed), c.s1, { flat: true, label: { show: true, position: 'right', color: c.text, formatter: (p) => int(p.value) } })],
            }
          }} />
        </Card>
      ))}</div>
      <Card title="Recent runs" sub="Every pipeline run is recorded, including failed ones">
        <Table head={['Started', 'Dataset', 'Mode', 'Status', N('Rows in'), N('Quarantined'), N('Before'), N('After'), N('Seconds')]}
          rows={runs.map((r) => [when(r.started_at), r.dataset, cap(r.mode), <Tag kind={r.status}>{cap(r.status)}</Tag>, int(r.rows_in), int(r.rows_quarantined), dec(r.score_before), dec(r.score_after), dec(r.duration_s, 1)])} />
      </Card>
    </>
  }}</Load>
}

export function Profiling({ dataset }) {
  const state = useApi(`datasets/${dataset}/profile`)
  const [phase, setPhase] = useState('before')
  const [column, setColumn] = useState(null)
  useEffect(() => setColumn(null), [dataset])
  return <Load state={state}>{({ columns }) => {
    const list = columns.filter((c) => c.phase === phase)
    const cur = list.find((c) => c.column_name === column) || list[0]
    const s = cur.stats
    const facts = [
      ['Type', s.type], ['Rows', int(s.rows)], ['Missing', `${int(s.nulls)} (${pct(s.null_pct)})`], ['Distinct (approx.)', int(s.distinct_approx)],
      ['Minimum', s.min ?? '-'], ['Maximum', s.max ?? '-'],
      ...('mean' in s ? [['Mean', smart(s.mean)], ['Std. deviation', smart(s.stddev)], ['1st percentile', smart(s.p01)], ['Median', smart(s.median)], ['99th percentile', smart(s.p99)]] : []),
    ]
    const h = s.histogram, t = s.timeline, top = s.top
    return <>
      <div className="filters"><div className="seg">{['before', 'after'].map((p) => <button key={p} className={p === phase ? 'on' : ''} onClick={() => setPhase(p)}>{p === 'before' ? 'Raw data' : 'Clean data'}</button>)}</div></div>
      <div className="grid split">
        <div className="card cols">{list.map((c) => <button key={c.column_name} className={c === cur ? 'on' : ''} onClick={() => setColumn(c.column_name)}><span>{c.column_name}</span><span className="muted">{c.stats.nulls ? `${pct(c.stats.null_pct, 1)} missing` : 'complete'}</span></button>)}</div>
        <Card title={cur.column_name} sub={`Statistics use all ${int(s.rows)} rows. The chart uses a random sample of ${int(s.sample_rows)} rows.`}>
          <dl className="facts">{facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
          {h && <><p className="sub">Distribution between the 1st and 99th percentiles</p>
            <Chart key={`h${cur.column_name}`} label={`Distribution of ${cur.column_name}`} height={300} deps={[cur]} build={(c) => ({
              xAxis: { type: 'category', data: h.counts.map((_, i) => `${smart(h.edges[i])} to ${smart(h.edges[i + 1])}`) }, yAxis: { type: 'value' },
              series: [bar('Sampled rows', h.counts, c.s1, { barMaxWidth: 60, barCategoryGap: '6%' })],
            })} /></>}
          {t && <><p className="sub">Sampled rows per day</p>
            <Chart key={`t${cur.column_name}`} label={`Rows per day of ${cur.column_name}`} height={300} deps={[cur]} build={(c) => ({
              xAxis: { type: 'category', data: t.days }, yAxis: { type: 'value' }, series: [line('Sampled rows', t.counts, c.s1, { showSymbol: false })],
            })} /></>}
          {top && <><p className="sub">Most common values, as a share of sampled rows that have a value</p>
            <Chart key={`v${cur.column_name}`} label={`Top values of ${cur.column_name}`} height={320} deps={[cur]} build={(c) => {
              const r = [...top].reverse()
              return {
                grid: { right: 60 }, xAxis: { type: 'value', axisLabel: { formatter: '{value}%' } },
                yAxis: { type: 'category', data: r.map((x) => x.value), axisLabel: { color: c.text, width: 190, overflow: 'truncate' } }, tooltip: { valueFormatter: (v) => pct(v) },
                series: [bar('Share', r.map((x) => x.pct), c.s1, { flat: true, label: { show: true, position: 'right', color: c.text, formatter: (p) => pct(p.value, 1) } })],
              }
            }} /></>}
        </Card>
      </div>
    </>
  }}</Load>
}

const SCHEMA_RESULT = { converted: 'Converted safely', unexpected: 'Extra column', ok: 'Unreadable values' }

export function Rules({ dataset }) {
  const state = useApi(`datasets/${dataset}/rules`)
  const [dim, setDim] = useState('')
  const [sev, setSev] = useState('')
  const [only, setOnly] = useState(false)
  return <Load state={state}>{({ run, rules, schema }) => {
    const shown = rules.filter((r) => (!dim || r.dimension === dim) && (!sev || r.severity === sev) && (!only || r.failed > 0))
    const issues = schema.filter((s) => s.status !== 'ok' || s.cast_failures)
    return <>
      <Card title="Rules" sub={`${rules.length} rules, version ${run.rules_version}. A failed error rule sends the record to quarantine. A failed warning rule flags it.`}>
        <div className="filters">
          <select aria-label="Dimension" value={dim} onChange={(e) => setDim(e.target.value)}><option value="">All dimensions</option>{ORDER.map((d) => <option key={d} value={d}>{cap(d)}</option>)}</select>
          <select aria-label="Severity" value={sev} onChange={(e) => setSev(e.target.value)}><option value="">All severities</option><option value="error">Error</option><option value="warning">Warning</option></select>
          <label><input type="checkbox" checked={only} onChange={(e) => setOnly(e.target.checked)} /> Only rules with failures</label>
        </div>
        <Table head={['Rule', 'Check', 'Dimension', 'Severity', N('Checked'), N('Failed before'), N('Failure rate'), N('Failed after')]}
          rows={shown.map((r) => [
            <span className="mono nowrap">{r.rule_id}</span>, <>{r.description}<div className="mono muted">{r.definition}</div></>, cap(r.dimension),
            <Tag kind={r.severity}>{cap(r.severity)}</Tag>, int(r.checked), int(r.failed), pct(r.checked ? (100 * r.failed) / r.checked : 0, 3), int(r.failed_after),
          ])} />
      </Card>
      <div style={{ height: 16 }} />
      <Card title="Schema check" sub="Raw columns are compared with the expected schema before any rule runs. Missing columns or unsafe types stop the pipeline.">
        <p>{int(schema.length)} column checks ran across {new Set(schema.map((s) => s.file)).size} files. {issues.length ? `${issues.length} are worth knowing about:` : 'Every column matched.'}</p>
        {issues.length > 0 && <Table head={['File', 'Column', 'Expected', 'Found', 'Result', N('Unreadable values')]}
          rows={issues.map((s) => [s.file, s.column_name, s.expected ?? '-', s.actual ?? '-', SCHEMA_RESULT[s.status] ?? s.status, int(s.cast_failures)])} />}
      </Card>
    </>
  }}</Load>
}

export function Quarantine({ dataset }) {
  const [rule, setRule] = useState('')
  const [text, setText] = useState('')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  useEffect(() => {
    const t = setTimeout(() => { setSearch(text.trim()); setPage(1) }, 300)
    return () => clearTimeout(t)
  }, [text])
  const q = new URLSearchParams({ ...(rule && { rule }), ...(search && { search }) }).toString()
  const rules = useApi(`datasets/${dataset}/rules`)
  const state = useApi(`datasets/${dataset}/quarantine?page=${page}&${q}`)
  const names = Object.fromEntries((rules.data?.rules || []).map((r) => [r.rule_id, r]))
  return <>
    <div className="filters">
      <select aria-label="Failed rule" value={rule} onChange={(e) => { setRule(e.target.value); setPage(1) }}>
        <option value="">All failed rules</option>
        {Object.values(names).filter((r) => r.severity === 'error' && r.failed > 0).map((r) => <option key={r.rule_id} value={r.rule_id}>{r.description} ({int(r.failed)})</option>)}
      </select>
      <input aria-label="Search records" placeholder="Search values" value={text} onChange={(e) => setText(e.target.value)} />
      <a className="btn" href={`/api/datasets/${dataset}/quarantine.csv?${q}`}>Download CSV</a>
    </div>
    <Load state={state}>{(d) => {
      const cols = d.rows[0] ? Object.keys(d.rows[0].record) : []
      const pages = Math.max(1, Math.ceil(d.matching / d.size))
      return <Card title="Rejected records" sub={`${int(d.total_quarantined)} records are in quarantine. This view holds a sample of up to 60 per rule, and ${int(d.matching)} match your filters.`}>
        {!d.rows.length ? <div className="empty">No sampled records match these filters.</div> : <Table head={['Failed checks', ...cols]}
          rows={d.rows.map((r) => [
            <div style={{ minWidth: 230 }}>{r.rules.map((x) => <div key={x}><Tag kind={names[x]?.severity}>{names[x]?.description ?? x}</Tag></div>)}</div>,
            ...cols.map((c) => <span className="nowrap">{r.record[c] == null ? <em className="muted">missing</em> : String(r.record[c])}</span>),
          ])} />}
        <div className="pager">
          <button className="btn" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
          <span>Page {page} of {pages}</span>
          <button className="btn" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button>
        </div>
      </Card>
    }}</Load>
  </>
}

export function Compare({ dataset }) {
  const state = useApi(`datasets/${dataset}/compare`)
  const acc = useApi('accuracy')
  return <Load state={state}>{({ run, dimensions, nulls }) => {
    const get = (phase, d) => dimensions.find((x) => x.phase === phase && x.dimension === d)
    const dims = ORDER.filter((d) => get('before', d))
    const low = Math.min(...dimensions.map((d) => d.score))
    const cols = Object.entries(nulls).filter(([, v]) => v.before > 0)
    const tests = (acc.data || []).filter((a) => a.dataset === dataset)
    return <>
      <div className="note">The score after cleaning comes from running every rule again on the clean data. Removing bad records raises the score by itself, so read it together with the records removed.</div>
      <div className="grid g4">
        <Stat k="Score before" v={dec(run.score_before)} n="Raw data" />
        <Stat k="Score after" v={dec(run.score_after)} n={`${dec(run.score_after - run.score_before)} points higher`} />
        <Stat k="Records removed" v={pct((100 * run.rows_quarantined) / run.rows_in)} n={`${int(run.rows_quarantined)} records`} />
        <Stat k="Records kept" v={int(run.rows_clean)} n={`of ${int(run.rows_in)}`} />
      </div>
      <div className="grid g2">
        <Card title="Score by quality dimension" sub="Share of checks passed">
          <Chart label="Scores before and after by dimension" height={320} deps={[dimensions]} build={(c) => ({
            legend: {}, xAxis: { type: 'category', data: dims.map(cap), axisLabel: { interval: 0, hideOverlap: false } }, yAxis: { type: 'value', min: Math.floor(low / 10) * 10, max: 100, axisLabel: { formatter: '{value}%' } },
            tooltip: { valueFormatter: (v) => pct(v, 3) },
            series: [bar('Before', dims.map((d) => get('before', d).score), c.s2), bar('After', dims.map((d) => get('after', d)?.score), c.s1)],
          })} />
          <p className="sub">The axis does not start at zero, so small differences look larger.</p>
        </Card>
        <Card title="Exact values">
          <Table head={['Dimension', N('Before'), N('After'), N('Failed before'), N('Failed after')]}
            rows={dims.map((d) => [cap(d), pct(get('before', d).score, 3), pct(get('after', d)?.score, 3), int(get('before', d).failed), int(get('after', d)?.failed)])} />
          <h2 style={{ marginTop: 18 }}>Missing values by column</h2>
          {cols.length ? <Table head={['Column', N('Before'), N('After')]} rows={cols.map(([k, v]) => [k, pct(v.before), pct(v.after)])} /> : <p>No column has missing values.</p>}
        </Card>
      </div>
      {tests.length > 0 && <Card title="Detection accuracy test" sub="Known errors were added to a separate copy of clean records, then the same rules ran on it. Rows marked Outside the rules are errors that rules cannot see, which shows the limits of this method.">
        <Table head={['Error added', 'Expected rule', N('Added'), N('Caught'), N('Recall'), N('False alarms')]}
          rows={tests.map((a) => [<>{a.error_type} {!a.detectable && <Tag>Outside the rules</Tag>}</>, <span className="mono">{a.rule_id}</span>, int(a.injected), int(a.caught), pct(a.injected ? (100 * a.caught) / a.injected : 0, 1), `${int(a.false_alarms)} of ${int(a.controls)}`])} />
      </Card>}
    </>
  }}</Load>
}

const KIND = { source: 'var(--s4)', process: 'var(--s1)', dataset: 'var(--s3)', reference: 'var(--s5)', quarantine: 'var(--critical)', output: 'var(--s2)' }
const KIND_NAME = { source: 'Source file', process: 'Process', dataset: 'Dataset', reference: 'Reference data', quarantine: 'Quarantine', output: 'Result' }

function Graph({ graph, pick, setPick }) {
  const W = 196, H = 56, GX = 40, GY = 34
  const layerOf = Object.fromEntries(graph.nodes.map((n) => [n.id, n.layer]))
  const layers = Math.max(...graph.nodes.map((n) => n.layer)) + 1
  const by = Array.from({ length: layers }, (_, i) => graph.nodes.filter((n) => n.layer === i))
  const height = Math.max(...by.map((l) => l.length)) * (H + GY) + 30, width = layers * (W + GX) - GX + 4
  const pos = {}
  by.forEach((l, i) => l.forEach((n, j) => { pos[n.id] = [2 + i * (W + GX), 14 + j * (H + GY)] }))
  const path = (e) => {
    const [x1, y1] = pos[e.from], [x2, y2] = pos[e.to]
    // Edges that skip a layer run along the bottom so they never cross a node.
    if (layerOf[e.to] - layerOf[e.from] > 1) return `M${x1 + W} ${y1 + 16} h${GX / 3} V${height - 6} H${x2 - GX / 3} V${y2 + H - 12} H${x2}`
    const a = x1 + W, b = y1 + H / 2, d = y2 + H / 2
    return `M${a} ${b} C${a + GX / 2} ${b} ${x2 - GX / 2} ${d} ${x2} ${d}`
  }
  return <div className="scroll"><svg className="lin" style={{ display: 'block', width: '100%', minWidth: 960, maxWidth: width }} viewBox={`0 0 ${width} ${height}`} role="group" aria-label="Lineage graph">
    <defs><marker id="arr" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L8 4L0 8z" fill="var(--muted)" /></marker></defs>
    {graph.edges.map((e, i) => <path key={i} d={path(e)} fill="none" stroke={e.from === pick || e.to === pick ? 'var(--accent)' : 'var(--muted)'} strokeWidth="1.5" strokeDasharray={e.rows == null ? '4 4' : undefined} markerEnd="url(#arr)" />)}
    {graph.nodes.map((n) => (
      <g key={n.id} className={`node ${pick === n.id ? 'on' : ''}`} transform={`translate(${pos[n.id].join(' ')})`} tabIndex="0" role="button" aria-label={n.label} onClick={() => setPick(n.id)} onKeyDown={(e) => e.key === 'Enter' && setPick(n.id)}>
        <title>{n.label}</title>
        <rect width={W} height={H} rx="9" style={{ stroke: KIND[n.kind] }} />
        <circle cx="16" cy="20" r="4" fill={KIND[n.kind]} />
        <text x="27" y="24">{n.label.length > 27 ? `${n.label.slice(0, 25)}…` : n.label}</text>
        <text x="27" y="42" className="r">{n.rows == null ? KIND_NAME[n.kind] : `${int(n.rows)} rows`}</text>
      </g>
    ))}
  </svg></div>
}

export function Lineage({ dataset }) {
  const [mode, setMode] = useState('batch')
  const [pick, setPick] = useState(null)
  const m = dataset === 'nyc_taxi' ? mode : 'batch'
  const state = useApi(`datasets/${dataset}/lineage?mode=${m}`)
  useEffect(() => setPick(null), [m])
  return <>
    {dataset === 'nyc_taxi' && <div className="filters"><div className="seg">{['batch', 'stream'].map((x) => <button key={x} className={x === m ? 'on' : ''} onClick={() => setMode(x)}>{x === 'batch' ? 'Batch pipeline' : 'Streaming pipeline'}</button>)}</div></div>}
    <Load state={state}>{({ run, graph }) => {
      const cur = graph.nodes.find((n) => n.id === pick)
      return <Card title="How the data moved" sub={`Run ${run.run_id}. Select a step for details.`}>
        <Graph graph={graph} pick={pick} setPick={setPick} />
        <div style={{ marginTop: 14 }}>
          {Object.keys(KIND).filter((k) => graph.nodes.some((n) => n.kind === k)).map((k) => <span className="tag" key={k}><span className="dot" style={{ background: KIND[k] }} />{KIND_NAME[k]}</span>)}
          <span className="tag">Dashed line: used only for checking</span>
        </div>
        {cur && <dl className="facts"><div><dt>Step</dt><dd>{cur.label}</dd></div><div><dt>Kind</dt><dd>{KIND_NAME[cur.kind]}</dd></div><div><dt>Rows</dt><dd>{int(cur.rows)}</dd></div><div><dt>Details</dt><dd>{cur.detail}</dd></div></dl>}
      </Card>
    }}</Load>
  </>
}

export function Catalog({ dataset }) {
  const state = useApi('catalog')
  return <Load state={state}>{(all) => {
    const d = all.find((x) => x.name === dataset)
    if (!d) return <div className="card empty">This dataset has not been processed yet.</div>
    const i = d.info
    return <>
      <Card title={i.title} sub={i.description}>
        <dl className="facts">
          <div><dt>Owner</dt><dd>{i.owner}</dd></div><div><dt>License</dt><dd>{i.license}</dd></div><div><dt>Raw format</dt><dd>{i.format.toUpperCase()}</dd></div>
          <div><dt>Rules version</dt><dd className="mono">{i.rules_version}</dd></div><div><dt>Updated</dt><dd>{when(d.updated_at)}</dd></div>
          <div><dt>Source</dt><dd><a href={i.source_url} target="_blank" rel="noreferrer" style={{ color: 'var(--accent)' }}>Open source page</a></dd></div>
        </dl>
      </Card>
      <div style={{ height: 16 }} />
      <div className="grid g2">
        <Card title="Stored data"><Table head={['Layer', 'Location', N('Rows')]} rows={i.outputs.map((o) => [cap(o.layer), <span className="mono">{o.path}</span>, int(o.rows)])} /></Card>
        <Card title="Reference data"><Table head={['Name', 'Source']} rows={i.references.map((r) => [r.name, <span className="mono">{r.source}</span>])} /></Card>
      </div>
      <Card title="Columns" sub="Each column with the rules that protect it">
        <Table head={['Column', 'Raw name', 'Type', 'Meaning', 'Rules']} rows={i.columns.map((c) => [<b>{c.name}</b>, c.source, <span className="mono">{c.type}</span>, c.description, c.rules.length ? c.rules.map((r) => <Tag key={r}>{r}</Tag>) : <span className="muted">Profiled only</span>])} />
      </Card>
    </>
  }}</Load>
}

export function Streaming() {
  const state = useApi('stream', 2000)
  return <Load state={state}>{({ run, batches, rules }) => {
    if (!run) return <div className="card empty">No stream has run yet. Start one with: run.bat stream</div>
    const sum = (k) => batches.reduce((a, b) => a + b[k], 0)
    const rowsIn = sum('rows_in'), secs = sum('duration_s'), deps = [batches.length, run.run_id]
    const fails = {}
    batches.forEach((b) => Object.entries(b.failures).forEach(([k, v]) => { fails[k] = (fails[k] || 0) + v.failed }))
    const top = Object.entries(fails).filter(([, v]) => v).sort((a, b) => b[1] - a[1]).slice(0, 8)
    const x = { type: 'category', data: batches.map((b) => `Batch ${b.batch_id}`) }
    return <>
      <div className="filters">
        {run.status === 'running' ? <><span className="live" /><b>Stream is running</b></> : <Tag kind={run.status}>{run.status === 'success' ? 'Finished' : cap(run.status)}</Tag>}
        <span className="muted">Started {when(run.started_at)}. This page refreshes every 2 seconds.</span>
      </div>
      <div className="grid g4">
        <Stat k="Records received" v={int(rowsIn)} n={`${batches.length} micro-batches`} />
        <Stat k="Quarantined" v={int(sum('rows_quarantined'))} n={rowsIn ? `${pct((100 * sum('rows_quarantined')) / rowsIn)} of records` : ''} />
        <Stat k="Latest quality score" v={dec(batches.at(-1)?.score)} n="Raw data in the last batch" />
        <Stat k="Processing speed" v={secs ? int(rowsIn / secs) : '-'} n="Records per second of processing" />
      </div>
      <div className="grid g2">
        <Card title="Records per micro-batch" sub="Clean and quarantined">
          <Chart label="Records per batch" deps={deps} build={(c) => ({
            legend: {}, xAxis: x, yAxis: { type: 'value', axisLabel: { formatter: compact } }, tooltip: { valueFormatter: int },
            series: [bar('Clean', batches.map((b) => b.rows_clean), c.s1, { stack: 'a', barMaxWidth: 40, itemStyle: { color: c.s1, borderColor: c.surface, borderWidth: 1 } }), bar('Quarantined', batches.map((b) => b.rows_quarantined), c.s2, { stack: 'a', barMaxWidth: 40 })],
          })} />
        </Card>
        <Card title="Quality score per micro-batch" sub="Score of the arriving data, before cleaning">
          <Chart label="Score per batch" deps={deps} build={(c) => ({ xAxis: x, yAxis: { type: 'value', scale: true, axisLabel: { formatter: (v) => dec(v, 1) } }, tooltip: { valueFormatter: (v) => dec(v) }, series: [line('Score', batches.map((b) => b.score), c.s1)] })} />
        </Card>
        <Card title="Processing time per micro-batch" sub="Seconds, including duplicate checks against earlier batches">
          <Chart label="Seconds per batch" deps={deps} build={(c) => ({ xAxis: x, yAxis: { type: 'value' }, tooltip: { valueFormatter: (v) => `${dec(v, 1)} s` }, series: [line('Seconds', batches.map((b) => b.duration_s), c.s1)] })} />
        </Card>
        <Card title="Most failed rules in this stream"><Table head={['Rule', N('Failed records')]} rows={top.map(([k, v]) => [rules[k] ?? k, int(v)])} /></Card>
      </div>
    </>
  }}</Load>
}

export function Scalability() {
  const state = useApi('benchmarks')
  return <Load state={state}>{(b) => {
    if (!b.length) return <div className="card empty">No benchmark results yet. Run: run.bat benchmark</div>
    const sizes = [...new Set(b.map((x) => x.rows))], threads = [...new Set(b.map((x) => x.threads))].sort((a, c) => a - c)
    const at = (n, t, k) => b.find((x) => x.rows === n && x.threads === t)?.[k]
    const best = b.reduce((a, x) => (x.rows_per_s > a.rows_per_s ? x : a))
    const name = (t) => `${t} thread${t > 1 ? 's' : ''}`
    return <>
      <div className="note">These tests ran on one laptop with 2 physical cores and 4 threads. They show how the framework scales on a single machine, not on a cluster.</div>
      <div className="grid g4">
        <Stat k="Fastest rate" v={int(best.rows_per_s)} n="Rows per second" />
        <Stat k="Reached with" v={name(best.threads)} n={`${int(best.rows)} rows`} />
        <Stat k="Largest test" v={compact(Math.max(...sizes))} n="Rows, all rules applied" />
        <Stat k="Best speedup" v={`${dec(Math.max(...b.map((x) => x.speedup || 0)))}x`} n="Compared with 1 thread" />
      </div>
      <div className="grid g2">
        <Card title="Time as data grows" sub="Mean seconds to validate, split and write, by number of rows">
          <Chart label="Seconds by rows and threads" height={320} deps={[b]} build={(c) => ({
            legend: {}, xAxis: { type: 'category', data: sizes.map((n) => `${compact(n)} rows`) }, yAxis: { type: 'value' }, tooltip: { valueFormatter: (v) => `${dec(v, 1)} s` },
            series: threads.map((t, i) => line(name(t), sizes.map((n) => at(n, t, 'seconds')), c[`s${i + 1}`])),
          })} />
        </Card>
        <Card title="Speedup as threads grow" sub="Compared with 1 thread on the same data">
          <Chart label="Speedup by threads" height={320} deps={[b]} build={(c) => ({
            legend: {}, xAxis: { type: 'category', data: sizes.map((n) => `${compact(n)} rows`) }, yAxis: { type: 'value', axisLabel: { formatter: '{value}x' } }, tooltip: { valueFormatter: (v) => `${dec(v)}x` },
            series: threads.map((t, i) => bar(name(t), sizes.map((n) => at(n, t, 'speedup')), c[`s${i + 1}`])),
          })} />
        </Card>
      </div>
      <Card title="All measurements">
        <Table head={[N('Rows'), N('Threads'), N('Mean seconds'), N('Range'), N('Runs'), N('Rows per second'), N('Speedup'), N('Efficiency')]}
          rows={b.map((x) => [int(x.rows), x.threads, dec(x.seconds, 1), `${dec(x.min, 1)} to ${dec(x.max, 1)}`, x.runs, int(x.rows_per_s), `${dec(x.speedup)}x`, pct(100 * x.efficiency, 0)])} />
      </Card>
    </>
  }}</Load>
}
