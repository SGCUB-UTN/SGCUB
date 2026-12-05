import { Menu } from '@mantine/core'

const TRIGGER_CLASS = 'inline-flex items-center justify-center gap-1.5 h-10 px-3 w-full sm:w-auto shrink-0 bg-surface-container-low hover:bg-surface-container-high border border-outline-variant/40 text-on-surface rounded text-base font-medium transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60'

function MenuIcon({ name }) {
  return <span className="material-symbols-outlined text-[20px] text-on-surface-variant" aria-hidden="true">{name}</span>
}

function ItemText({ label, hint }) {
  return (
    <span className="flex flex-col">
      <span className="text-base text-on-surface">{label}</span>
      {hint && <span className="text-sm text-on-surface-variant">{hint}</span>}
    </span>
  )
}

export default function LigaDocumentosMenu({
  scopeText,
  busy,
  planillasDisabledReason,
  zipDisabledReason,
  onPlanillas,
  onDocumentacion,
}) {
  const allDisabled = Boolean(planillasDisabledReason) && Boolean(zipDisabledReason)
  return (
    <Menu position="bottom-end" shadow="md" width={260} withinPortal>
      <Menu.Target>
        <button
          type="button"
          disabled={busy || allDisabled}
          className={TRIGGER_CLASS}
          title={allDisabled && !busy ? 'No hay planillas ni documentación disponible para descargar' : `Descargar documentación de ${scopeText}`}
        >
          <span className={`material-symbols-outlined text-[20px] ${busy ? 'animate-spin' : ''}`} aria-hidden="true">
            {busy ? 'progress_activity' : 'folder_zip'}
          </span>
          <span>{busy ? 'Descargando...' : 'Documentación'}</span>
          <span className="material-symbols-outlined text-[18px]" aria-hidden="true">expand_more</span>
        </button>
      </Menu.Target>
      <Menu.Dropdown className="p-1">
        <Menu.Label>{scopeText}</Menu.Label>
        <Menu.Item icon={<MenuIcon name="description" />} disabled={Boolean(planillasDisabledReason)} onClick={onPlanillas}>
          <ItemText label="Planillas (PDF)" hint={planillasDisabledReason || 'Jugadores con apto físico vigente'} />
        </Menu.Item>
        <Menu.Item icon={<MenuIcon name="folder_zip" />} disabled={Boolean(zipDisabledReason)} onClick={onDocumentacion}>
          <ItemText label="Documentos y fotos (ZIP)" hint={zipDisabledReason} />
        </Menu.Item>
      </Menu.Dropdown>
    </Menu>
  )
}
