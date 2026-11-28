import { useState } from 'react'
import { Menu } from '@mantine/core'

const TRIGGER_CLASS = 'inline-flex items-center justify-center gap-2 h-10 px-4 w-full sm:w-auto shrink-0 bg-surface-container-low hover:bg-surface-container text-on-surface border border-outline-variant/40 rounded-lg text-base font-semibold shadow-sm transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60 disabled:opacity-50 disabled:cursor-not-allowed'

const FORMATS = [
  { value: 'pdf', label: 'PDF', icon: 'picture_as_pdf', progress: 'Generando PDF...' },
  { value: 'csv', label: 'Excel (CSV)', icon: 'table_view', progress: 'Generando CSV...' },
]

export default function ReportExportMenu({ onExport, disabled = false }) {
  const [generating, setGenerating] = useState(null)
  const [error, setError] = useState('')

  const exportAs = async (format) => {
    setError('')
    setGenerating(format)
    try {
      await onExport(format.value)
    } catch (requestError) {
      setError(requestError.response?.data?.detail || `No se pudo generar el ${format.label}. Probá de nuevo.`)
    } finally {
      setGenerating(null)
    }
  }

  return (
    <div className="flex flex-col items-stretch sm:items-end gap-1 w-full sm:w-auto">
      <Menu position="bottom-end" shadow="md" width={200} withinPortal>
        <Menu.Target>
          <button type="button" disabled={disabled || Boolean(generating)} className={TRIGGER_CLASS}>
            <span className="material-symbols-outlined text-[20px]" aria-hidden="true">
              {generating ? 'progress_activity' : 'file_download'}
            </span>
            <span>{generating ? generating.progress : 'Exportar'}</span>
            {!generating && <span className="material-symbols-outlined text-[18px]" aria-hidden="true">expand_more</span>}
          </button>
        </Menu.Target>
        <Menu.Dropdown className="p-1">
          {FORMATS.map((format) => (
            <Menu.Item
              key={format.value}
              icon={<span className="material-symbols-outlined text-[20px] text-on-surface-variant" aria-hidden="true">{format.icon}</span>}
              onClick={() => exportAs(format)}
            >
              <span className="text-base text-on-surface">{format.label}</span>
            </Menu.Item>
          ))}
        </Menu.Dropdown>
      </Menu>
      {error && <p className="text-sm text-error" role="alert">{error}</p>}
    </div>
  )
}
