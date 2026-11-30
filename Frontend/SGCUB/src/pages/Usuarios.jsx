import { useMemo, useState } from 'react'
import { useAuth } from '../auth/useAuth'
import PageHeader from '../components/shared/PageHeader'
import StatCard from '../components/shared/StatCard'
import ConfirmUsuarioModal from '../components/usuarios/ConfirmUsuarioModal'
import UsuarioFormModal from '../components/usuarios/UsuarioFormModal'
import UsuariosTable from '../components/usuarios/UsuariosTable'
import { formatDni } from '../components/usuarios/usuarioFormat'
import useToast from '../hooks/useToast'
import useUsuarios from '../hooks/useUsuarios'

const format = (value) => value.toLocaleString('es-AR')

export default function Usuarios() {
  const { user } = useAuth()
  const {
    usuarios,
    isLoading,
    error,
    createUsuario,
    updateUsuario,
    deactivateUsuario,
    activateUsuario,
    resetPassword,
  } = useUsuarios()

  // Cada apertura usa una `key` nueva para que el modal arranque sin datos ni errores previos
  const [modalKey, setModalKey] = useState(0)
  const [form, setForm] = useState({ opened: false, usuario: null })
  const [confirmation, setConfirmation] = useState({ opened: false, action: null, usuario: null })
  const { showToast } = useToast()

  const totals = useMemo(() => {
    const active = usuarios.filter((usuario) => usuario.is_active)
    return {
      active: format(active.length),
      inactive: format(usuarios.length - active.length),
    }
  }, [usuarios])

  const openForm = (usuario = null) => {
    setModalKey((key) => key + 1)
    setForm({ opened: true, usuario })
  }

  const openConfirmation = (action) => (usuario) => {
    setModalKey((key) => key + 1)
    setConfirmation({ opened: true, action, usuario })
  }

  const handleSubmitForm = async (data) => {
    if (form.usuario) {
      await updateUsuario(form.usuario.id, data)
      showToast({ title: 'Usuario actualizado', description: `Se actualizaron los datos de ${data.first_name} ${data.last_name}.` })
      return
    }
    const created = await createUsuario(data)
    showToast({
      title: 'Usuario creado',
      description: `${created.full_name} ya puede ingresar. Su contraseña inicial es su DNI: ${formatDni(created.dni)}.`,
      duration: 10000,
    })
  }

  const confirmHandlers = {
    deactivate: async (usuario) => {
      await deactivateUsuario(usuario.id)
      showToast({ title: 'Usuario dado de baja', description: `${usuario.full_name} fue dado de baja.` })
    },
    activate: async (usuario) => {
      await activateUsuario(usuario.id)
      showToast({ title: 'Usuario reactivado', description: `${usuario.full_name} fue reactivado.` })
    },
    resetPassword: async (usuario) => {
      await resetPassword(usuario.id)
      showToast({
        title: 'Contraseña restablecida',
        description: `La contraseña de ${usuario.full_name} ahora es su DNI: ${formatDni(usuario.dni)}.`,
        duration: 10000,
      })
    },
  }

  return (
    <div className="w-full flex flex-col gap-5">
      <PageHeader
        breadcrumb={[{ label: 'Administración' }, { label: 'Usuarios' }]}
        title="Usuarios"
        actions={(
          <button
            type="button"
            onClick={() => openForm()}
            className="inline-flex items-center gap-2 bg-primary text-on-primary hover:bg-primary/90 px-4 py-2 rounded shadow-sm font-label-lg text-base font-medium transition-colors cursor-pointer"
          >
            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">person_add</span>
            <span className="text-xl"> Nuevo usuario</span>
          </button>
        )}
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 xl:gap-10">
        <StatCard label="Usuarios activos" value={totals.active} icon="badge" tone="positive" />
        <StatCard label="Dados de baja" value={totals.inactive} icon="person_off" tone="muted" />
      </div>

      <section aria-label="Usuarios">
        <UsuariosTable
          data={usuarios}
          isLoading={isLoading}
          error={error}
          currentUserId={user.id}
          onEdit={openForm}
          onResetPassword={openConfirmation('resetPassword')}
          onDeactivate={openConfirmation('deactivate')}
          onActivate={openConfirmation('activate')}
        />
      </section>

      <UsuarioFormModal
        key={`form-${modalKey}`}
        opened={form.opened}
        onClose={() => setForm((current) => ({ ...current, opened: false }))}
        onSubmit={handleSubmitForm}
        usuario={form.usuario}
      />

      <ConfirmUsuarioModal
        key={`confirm-${modalKey}`}
        opened={confirmation.opened}
        onClose={() => setConfirmation((current) => ({ ...current, opened: false }))}
        onConfirm={() => confirmHandlers[confirmation.action](confirmation.usuario)}
        action={confirmation.action}
        usuario={confirmation.usuario}
      />
    </div>
  )
}
