import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClientProvider } from '@tanstack/react-query'
import { createBrowserRouter, RouterProvider } from 'react-router-dom'
import './index.css'
import App from './App.tsx'
import { Toaster } from './components/ui/sonner'
import { queryClient } from './lib/queryClient'
import { ThemeProvider } from './context/ThemeContext'

const router = createBrowserRouter([{ path: '*', element: <><App /><Toaster position="top-right" richColors /></> }]);

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <ThemeProvider><RouterProvider router={router}/></ThemeProvider>
    </QueryClientProvider>
  </StrictMode>,
)
