import {Navigate,Route,Routes} from 'react-router-dom'
import SourcesPage from './features/sources/SourcesPage'
import ClipsPage,{OpenClip} from './pages/ClipsPage'
import ExportsPage from './pages/ExportsPage'
import SettingsPage from './pages/SettingsPage'
export default function WorkspaceRoutes(){return <Routes><Route path="/" element={<Navigate to="/lives" replace/>}/><Route path="/lives" element={<SourcesPage/>}/><Route path="/lives/:sourceId" element={<SourcesPage/>}/><Route path="/clips" element={<ClipsPage/>}/><Route path="/clips/:clipId" element={<OpenClip/>}/><Route path="/exports" element={<ExportsPage/>}/><Route path="/exports/:exportId" element={<ExportsPage/>}/><Route path="/settings" element={<SettingsPage/>}/><Route path="*" element={<Navigate to="/lives" replace/>}/></Routes>}
