import { createBrowserRouter, Navigate } from 'react-router-dom'
import MainLayout from './layouts/MainLayout'
import AdminLayout from './layouts/AdminLayout'
import ProtectedRoute from './auth/ProtectedRoute'
import RequirePermission from './auth/RequirePermission'
import { PERMISSIONS } from './auth/permissions'
import Login from './pages/Login'
import Principal from './pages/Principal'
import AdminPage from './pages/AdminPage'
import Socios from './pages/Socios'
import Jugadores from './pages/Jugadores'
import JugadorDetail from './pages/JugadorDetail'
import JugadorForm from './pages/JugadorForm'
import SocioDetail from './pages/SocioDetail'
import DocenteDetail from './pages/DocenteDetail'
import DocenteForm from './pages/DocenteForm'
import SocioForm from './pages/SocioForm'
import Categorias from './pages/Categorias'
import Docentes from './pages/Docentes'
import Cuotas from './pages/Cuotas'
import ResumenFinanciero from './pages/ResumenFinanciero'
import Caja from './pages/Caja'
import Morosidad from './pages/Morosidad'
import Becados from './pages/Becados'
import ReportesPadron from './pages/ReportesPadron'

import CategoriaDetail from './pages/CategoriaDetail'
import Ligas from './pages/Ligas'
import LigaDetail from './pages/LigaDetail'

import Usuarios from './pages/Usuarios'
import ChangePassword from './pages/ChangePassword'
import { CHANGE_PASSWORD_PATH } from './auth/paths'
import DocumentacionDashboard from './pages/DocumentacionDashboard'
import Comunicaciones from './pages/Comunicaciones'
import HistorialComunicaciones from './pages/HistorialComunicaciones'
import NotificacionDetail from './pages/NotificacionDetail'
import Automatizaciones from './pages/Automatizaciones'
import RecategorizacionRevision from './pages/RecategorizacionRevision'
import Configuracion from './pages/Configuracion'
import NotFound from './pages/NotFound'
export const router = createBrowserRouter([
  {
    path: '/login',
    element: <Login />,
  },
  {
    element: <ProtectedRoute />,
    children: [
      {
        path: CHANGE_PASSWORD_PATH,
        element: <ChangePassword />,
      },
      {
        path: '/',
        element: <MainLayout />,
        children: [
          {
            index: true,
            element: <Principal />,
          },
          {
            path: 'padron',
            children: [
              {
                index: true,
                element: <Navigate to="socios" replace />,
              },
              {
                path: 'socios',
                element: <Socios />,
              },
              {
                path: 'socios/nuevo',
                element: <SocioForm />,
              },
              {
                path: 'socios/:id',
                element: <SocioDetail />,
              },
              {
                path: 'socios/:id/editar',
                element: <SocioForm />,
              },
              {
                path: 'jugadores',
                element: <Jugadores />,
              },
              {
                path: 'jugadores/nuevo',
                element: <JugadorForm />,
              },
              {
                path: 'jugadores/:id',
                element: <JugadorDetail />,
              },
              {
                path: 'jugadores/:id/editar',
                element: <JugadorForm />,
              },
              {
                path: 'categorias',
                element: <Categorias />,
              },
              {
                path: 'docentes',
                element: <Docentes />,
              },
              {
                path: 'docentes/nuevo',
                element: <DocenteForm />,
              },
              {
                path: 'docentes/:id',
                element: <DocenteDetail />,
              },
              {
                path: 'docentes/:id/editar',
                element: <DocenteForm />,
              },
              {
                path: 'categorias/:id',
                element: <CategoriaDetail />,
              },
              {
                path: 'ligas',
                element: <Ligas />,
              },
              {
                path: 'ligas/:id',
                element: <LigaDetail />,
              },
              {
                path: 'reportes',
                element: <ReportesPadron />,
              },
            ],
          },
          {
            path: 'finanzas',
            children: [
              {
                index: true,
                element: <Navigate to="cuotas" replace />,
              },
              {
                path: 'cuotas',
                element: <Cuotas />,
              },
            ],
          },
          {
            path: 'resumen-financiero',
            element: <ResumenFinanciero />,
          },
          {
            path: 'morosidad',
            element: <Morosidad />,
          },
          {
            path: 'becados',
            element: <Becados />,
          },
          {
            path: 'caja',
            element: <Caja />,
          },
          {
            path: 'documental',
            element: <DocumentacionDashboard />,
          },
          {
            path: 'comunicaciones',
            element: <HistorialComunicaciones />,
          },
          {
            path: 'comunicaciones/nuevo',
            element: <Comunicaciones />,
          },
          {
            path: 'comunicaciones/:id',
            element: <NotificacionDetail />,
          },
          {
            path: 'comunicaciones/historial',
            element: <Navigate to="/comunicaciones" replace />,
          },
          {
            path: 'administracion',
            element: <Navigate to="/configuracion" replace />,
          },
          {
            path: 'configuracion',
            element: <Configuracion />,
          },
          // Secciones del rol Administrador
          {
            element: <RequirePermission permission={PERMISSIONS.manageUsers} />,
            children: [
              {
                path: 'usuarios',
                element: <Usuarios />,
              },
            ],
          },
          {
            element: <RequirePermission permission={PERMISSIONS.manageAutomations} />,
            children: [
              {
                path: 'automatizaciones',
                element: <Automatizaciones />,
              },
              {
                path: 'automatizaciones/recategorizacion',
                element: <RecategorizacionRevision />,
              },
            ],
          },
          {
            path: 'docentes',
            element: <Docentes />,
          },
          {
            path: 'docentes/nuevo',
            element: <DocenteForm />,
          },
          {
            path: 'docentes/:id',
            element: <DocenteDetail />,
          },
          {
            path: 'docentes/:id/editar',
            element: <DocenteForm />,
          },
          {
            path: 'categorias/:id',
            element: <CategoriaDetail />,
          },
          {
            path: '*',
            element: <NotFound />,
          },
        ],
      },
    ],

    label: 'Inicio',
    showInNavigation: false,
  },
  {
    path: '/admin',
    element: <AdminLayout />,
    children: [
      {
        index: true,
        element: <AdminPage />,
      },
    ],
    label: 'Admin',
    showInNavigation: true,
  },
])
