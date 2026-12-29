import { useEffect, useRef, useState } from 'react'
import * as echarts from 'echarts/core'
import { BarChart, LineChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { SVGRenderer } from 'echarts/renderers'

echarts.use([BarChart, LineChart, GridComponent, LegendComponent, TooltipComponent, SVGRenderer])

export const int = (v) => (v == null ? '-' : Math.round(v).toLocaleString('en-US'))
export const dec = (v, d = 2) => (v == null ? '-' : Number(v).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d }))
export const pct = (v, d = 2) => (v == null ? '-' : `${dec(v, d)}%`)
export const smart = (v) => (typeof v !== 'number' ? v ?? '-' : Number.isInteger(v) ? int(v) : dec(v))
export const compact = (v) => Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 }).format(v)
export const when = (iso) => (iso ? new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : '-')
export const cap = (s) => s[0].toUpperCase() + s.slice(1)

export function useApi(path, every) {
  const [state, set] = useState({ loading: true })
  useEffect(() => {
    let live = true
    set({ loading: true })
    const load = () =>
      fetch(`/api/${path}`)
        .then(async (r) => (r.ok ? r.json() : Promise.reject(new Error((await r.json().catch(() => ({}))).detail || `Request failed (${r.status})`))))
        .then((data) => live && set({ data }))
        .catch((e) => live && set((s) => (s.data ? s : { error: e.message })))
    load()
    const t = every && setInterval(load, every)
    return () => { live = false; clearInterval(t) }
  }, [path, every])
  return state
}

export function Load({ state, children: Body }) {
  if (state.error) return <div className="card empty">{state.error}. Run the pipeline, then refresh this page.</div>
  if (state.loading) return <div className="card empty">Loading results</div>
  return Body(state.data)
}

export const Card = ({ title, sub, children, className = '' }) => (
  <section className={`card ${className}`}>{title && <h2>{title}</h2>}{sub && <p className="sub">{sub}</p>}{children}</section>
)

export const Stat = ({ k, v, n }) => <div className="card stat"><div className="k">{k}</div><div className="v">{v}</div><div className="n">{n}</div></div>

const TAG_COLOR = { error: 'var(--critical)', warning: 'var(--warning)', success: 'var(--good)', failed: 'var(--critical)', running: 'var(--accent)' }
export const Tag = ({ kind, children }) => <span className="tag">{TAG_COLOR[kind] && <span className="dot" style={{ background: TAG_COLOR[kind] }} />}{children}</span>

export function Table({ head, rows }) {
  return (
    <div className="scroll"><table>
      <thead><tr>{head.map((h, i) => <th key={i} className={h.num ? 'num' : ''}>{h.t ?? h}</th>)}</tr></thead>
      <tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className={head[j].num ? 'num' : ''}>{c}</td>)}</tr>)}</tbody>
    </table></div>
  )
}

const token = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim()

/** Wraps ECharts. `build` gets the theme colors and returns an option. */
export function Chart({ build, height = 280, label, deps = [] }) {
  const el = useRef(null)
  useEffect(() => {
    const chart = echarts.init(el.current, null, { renderer: 'svg' })
    const draw = () => {
      const c = Object.fromEntries(['s1', 's2', 's3', 's4', 's5', 'text', 'muted', 'border', 'surface'].map((k) => [k, token(`--${k}`)]))
      const o = build(c)
      const axis = (a) => {
        const value = a.type === 'value'
        return {
          axisLine: { show: !value, lineStyle: { color: c.border } }, axisTick: { show: false },
          splitLine: { show: value, lineStyle: { color: c.border } }, nameTextStyle: { color: c.muted }, ...a,
          axisLabel: { color: c.muted, hideOverlap: true, ...a.axisLabel },
        }
      }
      chart.setOption({
        animationDuration: 300, textStyle: { fontFamily: 'Segoe UI, sans-serif' }, series: o.series,
        grid: { left: 8, right: 20, top: o.legend ? 38 : 14, bottom: 8, containLabel: true, ...o.grid },
        legend: o.legend && { top: 0, left: 0, icon: 'roundRect', itemWidth: 12, itemHeight: 12, textStyle: { color: c.text }, ...o.legend },
        tooltip: { trigger: 'axis', confine: true, backgroundColor: c.surface, borderColor: c.border, textStyle: { color: c.text, fontSize: 12.5 }, axisPointer: { type: o.series[0]?.type === 'line' ? 'line' : 'shadow' }, ...o.tooltip },
        xAxis: axis(o.xAxis), yAxis: axis(o.yAxis),
      }, true)
    }
    draw()
    const size = new ResizeObserver(() => chart.resize())
    size.observe(el.current)
    const theme = new MutationObserver(draw)
    theme.observe(document.documentElement, { attributeFilter: ['data-theme'] })
    return () => { size.disconnect(); theme.disconnect(); chart.dispose() }
  }, deps)
  return <div ref={el} role="img" aria-label={label} style={{ height, width: '100%' }} />
}

export const bar = (name, data, color, { flat, ...extra } = {}) => ({ name, type: 'bar', data, barMaxWidth: 22, barGap: '12%', itemStyle: { color, borderRadius: flat ? [0, 4, 4, 0] : [4, 4, 0, 0] }, ...extra })
export const line = (name, data, color, extra = {}) => ({ name, type: 'line', data, symbolSize: 8, lineStyle: { width: 2 }, itemStyle: { color }, ...extra })
