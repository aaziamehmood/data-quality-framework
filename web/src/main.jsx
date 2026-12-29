import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import './styles.css'
import { Catalog, Compare, Lineage, Overview, Profiling, Quarantine, Rules, Scalability, Streaming } from './pages.jsx'

// id, name, description, component, uses the dataset switch, icon path
const PAGES = [
  ['overview', 'Overview', 'Quality of every dataset at a glance.', Overview, false, 'M3 3h8v8H3zM13 3h8v5h-8zM13 10h8v11h-8zM3 13h8v8H3z'],
  ['profiling', 'Profiling', 'What each column holds before and after cleaning.', Profiling, true, 'M4 20V10M10 20V4M16 20v-7M22 20H2'],
  ['rules', 'Rules and violations', 'Every quality rule and how many records failed it.', Rules, true, 'M4 6l2 2 3-4M4 14l2 2 3-4M13 6h8M13 14h8M13 20h8'],
  ['quarantine', 'Quarantine explorer', 'Rejected records and the reasons they were rejected.', Quarantine, true, 'M12 3l9 16H3zM12 10v4M12 17v.01'],
  ['compare', 'Before vs after', 'How much quality improved, and what it cost in records.', Compare, true, 'M4 7h14l-4-4M20 17H6l4 4'],
  ['lineage', 'Lineage', 'Where the data came from and every step it went through.', Lineage, true, 'M3 5h5v4H3zM3 15h5v4H3zM16 10h5v4h-5zM8 7h4v10H8M12 12h4'],
  ['catalog', 'Metadata catalog', 'Sources, licenses, columns and storage locations.', Catalog, true, 'M5 3h14v18H5zM9 8h6M9 12h6M9 16h4'],
  ['streaming', 'Live streaming', 'March 2025 taxi records checked as they arrive.', Streaming, false, 'M2 12h4l3-8 5 16 3-8h5'],
  ['scalability', 'Scalability', 'Runtime with more data and more threads.', Scalability, false, 'M4 20L20 4M20 4h-7M20 4v7'],
]
const DATASETS = [['nyc_taxi', 'NYC Taxi'], ['online_retail', 'Online Retail']]

function read() {
  const [p, d] = location.hash.slice(2).split('/')
  return [PAGES.some((x) => x[0] === p) ? p : 'overview', DATASETS.some((x) => x[0] === d) ? d : 'nyc_taxi']
}

function App() {
  const [[page, dataset], go] = useState(read)
  const [theme, setTheme] = useState(localStorage.getItem('theme') || 'light')
  useEffect(() => {
    const f = () => { go(read()); scrollTo(0, 0) }
    addEventListener('hashchange', f)
    return () => removeEventListener('hashchange', f)
  }, [])
  useEffect(() => { document.documentElement.dataset.theme = theme; localStorage.setItem('theme', theme) }, [theme])
  const [, title, sub, Page, scoped] = PAGES.find((p) => p[0] === page)
  return <div className="app">
    <aside className="side">
      <div className="brand">
        <svg width="32" height="32" viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="8" fill="#257de0" /><path d="M9 16.5l5 5 9-11" fill="none" stroke="#fff" strokeWidth="3.4" strokeLinecap="round" strokeLinejoin="round" /></svg>
        <div>Data Quality<small>and Governance</small></div>
      </div>
      <nav className="nav">{PAGES.map(([id, name, , , , icon]) => (
        <a key={id} href={`#/${id}/${dataset}`} className={id === page ? 'on' : ''} aria-current={id === page ? 'page' : undefined}>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" strokeLinecap="round" aria-hidden="true"><path d={icon} /></svg>{name}
        </a>
      ))}</nav>
      <footer>Big Data Analytics<br />Air University Islamabad</footer>
    </aside>
    <main>
      <header className="top">
        <div><h1>{title}</h1><p>{sub}</p></div>
        <div className="tools">
          {scoped && <div className="seg" role="group" aria-label="Dataset">{DATASETS.map(([id, name]) => <button key={id} className={id === dataset ? 'on' : ''} aria-pressed={id === dataset} onClick={() => { location.hash = `/${page}/${id}` }}>{name}</button>)}</div>}
          <button className="btn" onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>{theme === 'dark' ? 'Light mode' : 'Dark mode'}</button>
        </div>
      </header>
      <Page key={`${page}-${dataset}`} dataset={dataset} />
    </main>
  </div>
}

createRoot(document.getElementById('root')).render(<App />)
