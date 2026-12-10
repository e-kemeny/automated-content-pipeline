import { useApplicationJob } from './applicationJob'
import { Exports } from './components/ExportLibrary'
import { selectExportForReview } from './exportLibrary'
import { getPlayableArtifacts } from './review'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { isTauri } from '@tauri-apps/api/core'
import { ProcessingStudio } from './components/ProcessingStudio'
import { DiagnosticJob } from './components/DiagnosticJob'
import { RuntimeStatus } from './components/RuntimeStatus'
import { Brand } from './components/Brand'
import { Icon } from './components/Icons'
import { Studio, Review } from './components/Workspaces'
import type { SelectedFile } from './components/Workspaces'
const screens = [{ id: 'studio', label: 'Studio' }, { id: 'review', label: 'Review' }, { id: 'exports', label: 'Exports' }] as const
type Screen = typeof screens[number]['id']
export default function App() {
 const controller=useApplicationJob()
 const artifacts=getPlayableArtifacts(controller.job)
 const selected=artifacts.find(a=>a.path===controller.selectedPath)??null
 const [screen, setScreen] = useState<Screen>('studio')
 const workspace = useRef<HTMLElement>(null)
 useLayoutEffect(() => { workspace.current?.scrollTo({ top: 0, left: 0, behavior: 'instant' }) }, [screen])
 const [file, setFile] = useState<SelectedFile | null>(null)
 const [motion, setMotion] = useState(true)
 const [visible, setVisible] = useState(!document.hidden)
 useEffect(()=>{ const update=()=>setVisible(!document.hidden); document.addEventListener('visibilitychange',update); return ()=>document.removeEventListener('visibilitychange',update) },[])
 return <div className="studio-app" data-motion={motion && visible ? 'on' : 'off'}>
  <a className="skip-link" href="#workspace">Skip to workspace</a>
  <header className="app-header"><Brand/><RuntimeStatus/></header>
  <aside className="navigation-rail"><nav aria-label="Main navigation">{screens.map(item=><button className="nav-button" key={item.id} onClick={()=>setScreen(item.id)} aria-current={screen===item.id?'page':undefined}><Icon name={item.id}/><span>{item.label}</span></button>)}</nav><button className="motion-button" aria-label={motion?'Pause decorative motion':'Enable decorative motion'} aria-pressed={!motion} onClick={()=>setMotion(!motion)} title={motion?'Pause decorative motion':'Enable decorative motion'}><Icon name={motion?'pause':'spark'}/><span>Motion</span></button></aside>
  <main ref={workspace} id="workspace" tabIndex={-1}>
   <div className="workspace-heading"><h1>{screens.find(s=>s.id===screen)?.label}</h1></div>
   {isTauri() && <ProcessingStudio visible={screen==='studio'} controller={controller}/>}
   {import.meta.env.DEV && screen==='studio' && <details className="developer-tools"><summary>Developer diagnostics</summary><DiagnosticJob visible controller={controller}/></details>}
   <div className="screen-transition" key={screen}>{screen==='studio'?(isTauri()?null:<Studio selected={file} onSelect={setFile}/>):screen==='review'?<Review job={controller.job} artifacts={artifacts} selected={selected} onSelect={controller.select}/>:<Exports key={`${controller.job?.jobId}:${controller.job?.revision}`} job={controller.job} onReview={index=>selectExportForReview(controller.job,index,controller.select,()=>setScreen('review'))}/>}</div>

  </main>
 </div>
}
