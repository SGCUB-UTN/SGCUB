import { useCallback, useEffect, useState } from 'react'
import { ejecutarBackup, getEstadoBackup } from '../../api/configuracion'
import { formatCount, formatDateTime } from '../cuota/cuotaPeriod'
import { getErrorMessage } from '../personas/format'
import { formatFileSize } from '../shared/fileSize'
import { TONOS_BADGE } from '../shared/statusTones'
import { SMALL_BUTTON_CLASSES, compactInputClass } from './settingsForm'
import { CompactField, Notice, SettingsSection } from './settingsParts'

const POLL_INTERVAL_MS = 3000
const EXAMPLE_FOLDER = 'C:\\backups-sgcub'
const BADGE_CLASS = 'inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold'

function FolderSection({ config }) {
  const error = config.errors.general.ruta_backup
  return (
    <SettingsSection
      icon="folder"
      title="Carpeta de backup"
      description="Dónde se guardan la copia de la base de datos y de la documentación. El cambio se aplica al guardar."
    >
      <CompactField
        id="ruta_backup"
        label="Ruta de la carpeta"
        help={`Por ejemplo ${EXAMPLE_FOLDER}. Dejala vacía para desactivar el backup.`}
        error={error}
      >
        <input
          id="ruta_backup"
          className={compactInputClass(Boolean(error), 'font-mono')}
          maxLength={260}
          placeholder={EXAMPLE_FOLDER}
          spellCheck={false}
          value={config.draft.general.ruta_backup ?? ''}
          onChange={(event) => config.setGeneralField('ruta_backup', event.target.value)}
        />
      </CompactField>
      <Notice tone="info">
        Para subir el backup a Google Drive, usá una carpeta local y no la unidad G:. En Google Drive para escritorio entrá a
        {' '}<strong>Preferencias → Mi computadora → Agregar carpeta</strong>, elegí esta carpeta y marcá
        {' '}<strong>Sincronizar con Google Drive</strong>. La unidad G: solo existe mientras hay una sesión de Windows abierta,
        y el backup automático se hace de madrugada.
      </Notice>
    </SettingsSection>
  )
}

const originLabel = (execution) => {
  if (execution.origin !== 'Manual') return 'Automático'
  return execution.user ? `Manual, por ${execution.user}` : 'Manual'
}

const documentsLabel = (execution) => {
  const copied = `${formatCount(execution.documents_copied)} ${execution.documents_copied === 1 ? 'archivo copiado' : 'archivos copiados'}`
  if (!execution.documents_removed) return copied
  return `${copied}, ${formatCount(execution.documents_removed)} ${execution.documents_removed === 1 ? 'eliminado' : 'eliminados'}`
}

function Detail({ label, children }) {
  return (
    <div className="flex min-w-0 flex-col gap-0.5">
      <dt className="text-xs font-medium text-on-surface-variant">{label}</dt>
      <dd className="min-w-0 text-base text-on-surface">{children}</dd>
    </div>
  )
}

function ExecutionDetails({ execution, lastSuccess }) {
  if (!execution.successful) {
    return (
      <div className="flex flex-col gap-3">
        <Notice tone="error">
          El backup del {formatDateTime(execution.finished_at)} falló: {execution.error || 'error desconocido'}
        </Notice>
        <p className="text-base text-on-surface-variant">
          {lastSuccess
            ? `Último backup correcto: ${formatDateTime(lastSuccess.finished_at)} (${formatFileSize(lastSuccess.size)}).`
            : 'Todavía no hay ningún backup correcto.'}
        </p>
      </div>
    )
  }
  return (
    <dl className="grid grid-cols-1 gap-x-6 gap-y-4 sm:grid-cols-2">
      <Detail label="Fecha">{formatDateTime(execution.finished_at)}</Detail>
      <Detail label="Resultado"><span className={`${BADGE_CLASS} ${TONOS_BADGE.ok}`}>Correcto</span></Detail>
      <Detail label="Origen">{originLabel(execution)}</Detail>
      <Detail label="Tamaño de la base de datos">{formatFileSize(execution.size)}</Detail>
      <Detail label="Documentación">{documentsLabel(execution)}</Detail>
      <Detail label="Archivo"><span className="break-all font-mono text-sm">{execution.file}</span></Detail>
    </dl>
  )
}

function LastBackupSection({ savedFolder, folderChanged }) {
  const [status, setStatus] = useState(null)
  const [loadError, setLoadError] = useState('')
  const [runError, setRunError] = useState('')
  const [starting, setStarting] = useState(false)

  const load = useCallback(() => getEstadoBackup()
    .then((data) => {
      setStatus(data)
      setLoadError('')
    })
    .catch(() => setLoadError('No se pudo consultar el estado del backup.')), [])

  useEffect(() => {
    load()
  }, [load, savedFolder])

  const inProgress = Boolean(status?.in_progress)

  useEffect(() => {
    if (!inProgress) return undefined
    const interval = setInterval(load, POLL_INTERVAL_MS)
    return () => clearInterval(interval)
  }, [inProgress, load])

  const run = async () => {
    setStarting(true)
    setRunError('')
    try {
      setStatus(await ejecutarBackup())
    } catch (requestError) {
      setRunError(getErrorMessage(requestError, 'No se pudo iniciar el backup.'))
      load()
    } finally {
      setStarting(false)
    }
  }

  let blockedReason = ''
  if (!savedFolder) blockedReason = 'Configurá y guardá la carpeta de backup para poder ejecutarlo.'
  else if (folderChanged) blockedReason = 'Guardá los cambios de la carpeta antes de ejecutar el backup.'

  return (
    <SettingsSection
      icon="backup"
      title="Último backup"
      description="Se hace automáticamente todos los días; el horario se cambia en Automatizaciones."
      extra={(
        <button
          type="button"
          className={SMALL_BUTTON_CLASSES.primary}
          onClick={run}
          disabled={Boolean(blockedReason) || inProgress || starting}
          title={blockedReason || undefined}
        >
          <span className={`material-symbols-outlined text-[18px] ${inProgress ? 'animate-spin' : ''}`} aria-hidden="true">
            {inProgress ? 'progress_activity' : 'backup'}
          </span>
          {inProgress ? 'Haciendo backup...' : 'Hacer backup ahora'}
        </button>
      )}
    >
      {blockedReason && <p className="text-base text-on-surface-variant">{blockedReason}</p>}
      {runError && <Notice tone="error">{runError}</Notice>}
      {loadError && <Notice tone="error">{loadError}</Notice>}
      {inProgress && <Notice tone="info">Hay un backup en curso. Esta sección se actualiza sola cuando termina.</Notice>}
      {status && (status.last_execution
        ? <ExecutionDetails execution={status.last_execution} lastSuccess={status.last_success} />
        : !inProgress && <p className="text-base text-on-surface-variant">Todavía no se hizo ningún backup.</p>)}
    </SettingsSection>
  )
}

export default function BackupSettings({ config }) {
  const savedFolder = config.general?.ruta_backup ?? ''
  return (
    <div className="flex flex-col">
      <FolderSection config={config} />
      <LastBackupSection savedFolder={savedFolder} folderChanged={config.changes.general.includes('ruta_backup')} />
    </div>
  )
}
