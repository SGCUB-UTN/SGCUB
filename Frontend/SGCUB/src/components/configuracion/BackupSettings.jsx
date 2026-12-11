import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Modal, Text } from '@mantine/core'
import { ejecutarBackup, getEstadoBackup, restaurarBackup } from '../../api/configuracion'
import { formatCount, formatDateTime } from '../cuota/cuotaPeriod'
import { getErrorMessage } from '../personas/format'
import { formatFileSize } from '../shared/fileSize'
import { TONOS_BADGE } from '../shared/statusTones'
import { BUTTON_CLASSES, SMALL_BUTTON_CLASSES, compactInputClass } from './settingsForm'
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

function LastBackupSection({ savedFolder, folderChanged, status, loadError, load, setStatus }) {
  const [runError, setRunError] = useState('')
  const [starting, setStarting] = useState(false)

  const inProgress = Boolean(status?.in_progress)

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

const SOURCE_FOLDER = 'folder'
const SOURCE_UPLOAD = 'upload'

function RestoreBackupSection({ status, setStatus }) {
  const availableDumps = useMemo(() => status?.available_dumps ?? [], [status?.available_dumps])
  const hasDocsBackup = Boolean(status?.has_documentation_backup)
  const backupInProgress = Boolean(status?.in_progress)

  const [source, setSource] = useState(SOURCE_FOLDER)
  const [selectedDump, setSelectedDump] = useState('')
  const [restoreDocs, setRestoreDocs] = useState(true)
  const [uploadedFile, setUploadedFile] = useState(null)
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [restoring, setRestoring] = useState(false)
  const [restoreError, setRestoreError] = useState('')
  const [restoreSuccess, setRestoreSuccess] = useState('')
  const fileInputRef = useRef(null)

  useEffect(() => {
    if (availableDumps.length === 0) {
      setSelectedDump('')
      return
    }
    if (!availableDumps.some((item) => item.filename === selectedDump)) {
      setSelectedDump(availableDumps[0].filename)
    }
  }, [availableDumps, selectedDump])

  const effectiveSource = availableDumps.length === 0 && source === SOURCE_FOLDER ? SOURCE_UPLOAD : source
  const canRestore = !backupInProgress && !restoring && (
    effectiveSource === SOURCE_FOLDER ? Boolean(selectedDump) : Boolean(uploadedFile)
  )

  const handleConfirmRestore = async () => {
    setConfirmOpen(false)
    setRestoring(true)
    setRestoreError('')
    setRestoreSuccess('')
    try {
      const response = await restaurarBackup(
        effectiveSource === SOURCE_UPLOAD
          ? { archivo: uploadedFile }
          : { archivoNombre: selectedDump, restaurarDocumentacion: hasDocsBackup && restoreDocs },
      )
      if (response.status) setStatus(response.status)
      const docsSummary = effectiveSource === SOURCE_FOLDER && hasDocsBackup && restoreDocs
        ? ` Documentación: ${formatCount(response.documents_copied)} ${response.documents_copied === 1 ? 'archivo copiado' : 'archivos copiados'}.`
        : ''
      setRestoreSuccess(`${response.detail || 'Backup restaurado correctamente.'}${docsSummary}`)
      if (effectiveSource === SOURCE_UPLOAD) {
        setUploadedFile(null)
        if (fileInputRef.current) fileInputRef.current.value = ''
      }
    } catch (requestError) {
      setRestoreError(getErrorMessage(requestError, 'No se pudo restaurar el backup.'))
    } finally {
      setRestoring(false)
    }
  }

  return (
    <SettingsSection
      icon="restore"
      title="Restaurar backup"
      description="Reemplaza la base de datos actual a partir de un archivo .dump guardado o subido manualmente."
      extra={(
        <button
          type="button"
          className={SMALL_BUTTON_CLASSES.danger}
          onClick={() => setConfirmOpen(true)}
          disabled={!canRestore}
        >
          <span className={`material-symbols-outlined text-[18px] ${restoring ? 'animate-spin' : ''}`} aria-hidden="true">
            {restoring ? 'progress_activity' : 'settings_backup_restore'}
          </span>
          {restoring ? 'Restaurando...' : 'Restaurar backup'}
        </button>
      )}
    >
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap gap-4">
          <label className="inline-flex items-center gap-2 text-sm font-medium text-on-surface cursor-pointer">
            <input
              type="radio"
              name="restore_source"
              checked={effectiveSource === SOURCE_FOLDER}
              disabled={availableDumps.length === 0 || restoring}
              onChange={() => setSource(SOURCE_FOLDER)}
            />
            Elegir de la carpeta de backups ({availableDumps.length})
          </label>
          <label className="inline-flex items-center gap-2 text-sm font-medium text-on-surface cursor-pointer">
            <input
              type="radio"
              name="restore_source"
              checked={effectiveSource === SOURCE_UPLOAD}
              disabled={restoring}
              onChange={() => setSource(SOURCE_UPLOAD)}
            />
            Subir archivo .dump
          </label>
        </div>

        {effectiveSource === SOURCE_FOLDER ? (
          <div className="flex flex-col gap-3">
            <CompactField id="restore_dump_select" label="Backup disponible">
              <select
                id="restore_dump_select"
                className={compactInputClass(false, 'font-mono text-sm')}
                value={selectedDump}
                disabled={restoring}
                onChange={(event) => setSelectedDump(event.target.value)}
              >
                {availableDumps.map((item) => (
                  <option key={item.filename} value={item.filename}>
                    {item.filename} — {formatDateTime(item.modified_at)} ({formatFileSize(item.size)})
                  </option>
                ))}
              </select>
            </CompactField>
            {hasDocsBackup && (
              <label className="inline-flex items-center gap-2 text-sm text-on-surface cursor-pointer">
                <input
                  type="checkbox"
                  checked={restoreDocs}
                  disabled={restoring}
                  onChange={(event) => setRestoreDocs(event.target.checked)}
                />
                Restaurar también la documentación y fotos guardadas en la carpeta
              </label>
            )}
          </div>
        ) : (
          <CompactField
            id="restore_dump_file"
            label="Archivo .dump"
            help="Solo restaura la base de datos. Útil para cargar un respaldo traído desde otro equipo."
          >
            <input
              ref={fileInputRef}
              id="restore_dump_file"
              type="file"
              accept=".dump"
              disabled={restoring}
              onChange={(event) => setUploadedFile(event.target.files?.[0] ?? null)}
              className="block w-full text-sm text-on-surface file:mr-3 file:rounded-lg file:border file:border-outline-variant/50 file:bg-surface-container-low file:px-3 file:py-1.5 file:text-sm file:font-medium file:text-on-surface hover:file:bg-surface-container cursor-pointer"
            />
          </CompactField>
        )}

        {restoreError && <Notice tone="error">{restoreError}</Notice>}
        {restoreSuccess && <Notice tone="info">{restoreSuccess}</Notice>}
      </div>

      <Modal
        opened={confirmOpen}
        onClose={() => setConfirmOpen(false)}
        centered
        title={<Text fw={700} size="lg">Confirmar restauración de backup</Text>}
      >
        <div className="flex flex-col gap-4">
          <p className="text-sm text-on-surface">
            Esta acción va a reemplazar <strong>toda la base de datos actual</strong> con{' '}
            <span className="font-mono">{effectiveSource === SOURCE_UPLOAD ? uploadedFile?.name : selectedDump}</span>.
          </p>
          <p className="text-sm text-error">
            Los datos cargados o modificados después de ese backup se van a perder.
          </p>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" className={BUTTON_CLASSES.secondary} onClick={() => setConfirmOpen(false)}>
              Cancelar
            </button>
            <button type="button" className={BUTTON_CLASSES.danger} onClick={handleConfirmRestore}>
              Sí, restaurar
            </button>
          </div>
        </div>
      </Modal>
    </SettingsSection>
  )
}

export default function BackupSettings({ config }) {
  const savedFolder = config.general?.ruta_backup ?? ''
  const [status, setStatus] = useState(null)
  const [loadError, setLoadError] = useState('')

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

  return (
    <div className="flex flex-col">
      <FolderSection config={config} />
      <LastBackupSection
        savedFolder={savedFolder}
        folderChanged={config.changes.general.includes('ruta_backup')}
        status={status}
        loadError={loadError}
        load={load}
        setStatus={setStatus}
      />
      <RestoreBackupSection status={status} setStatus={setStatus} />
    </div>
  )
}
