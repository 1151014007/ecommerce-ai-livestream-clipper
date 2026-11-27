import {Archive,Clapperboard,LogOut,Scissors,Settings2,Video} from 'lucide-react'
import {Link,NavLink} from 'react-router-dom'
import type {User} from '../lib/http'
export default function AppRail({user,onSignOut}:{user:User;onSignOut:()=>void}){
  return <aside className="sidebar"><Link className="sidebar-brand" to="/lives"><Clapperboard size={21}/><span>Clip Studio<small>电商直播切片</small></span></Link>
    <div className="workspace-switch"><span className="workspace-avatar">C</span><span>内容工作区<small>录像 → 可发布片段</small></span></div>
    <span className="rail-label">工作区</span><nav aria-label="主导航">{[{to:'/lives',label:'直播',Icon:Video},{to:'/clips',label:'切片',Icon:Scissors},{to:'/exports',label:'导出',Icon:Archive},{to:'/settings',label:'设置',Icon:Settings2}].map(({to,label,Icon})=><NavLink className={({isActive})=>'nav-item'+(isActive?' active':'')} to={to} key={to}><Icon size={16}/>{label}</NavLink>)}</nav>
    <div className="rail-note">保留原话，保留依据。<small>每次修改都有版本记录。</small></div>
    <div className="sidebar-bottom"><span className="account-avatar">{user.username[0].toUpperCase()}</span><span>{user.username}</span><button className="icon-button" aria-label="退出登录" onClick={onSignOut}><LogOut size={14}/></button></div>
  </aside>
}
