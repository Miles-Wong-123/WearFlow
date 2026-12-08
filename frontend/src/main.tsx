import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import AccountPage from './Account'

createRoot(document.getElementById('root')!).render(<StrictMode><AccountPage /></StrictMode>)
