import { Navigate, useParams } from 'react-router-dom'
import { emailDetailPath } from './emailRoutes'

export default function LegacyNotificationRedirect() {
  const { id } = useParams()
  return <Navigate to={emailDetailPath(id)} replace />
}
