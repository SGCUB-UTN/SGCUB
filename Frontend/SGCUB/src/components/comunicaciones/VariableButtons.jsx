import { MAIL_VARIABLES } from './mailVariables'

export default function VariableButtons({ onInsert, disabled = false }) {
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm text-on-surface-variant">Personalizar con:</span>
        {MAIL_VARIABLES.map((variable) => (
          <button
            key={variable.token}
            type="button"
            disabled={disabled}
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => onInsert(variable.token)}
            aria-label={`Insertar ${variable.token}: ${variable.help}`}
            title={variable.help}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-primary/30 bg-primary/5 hover:bg-primary/10 text-sm font-medium font-mono text-primary transition-colors cursor-pointer disabled:opacity-60 disabled:cursor-not-allowed focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60"
          >
            <span className="material-symbols-outlined text-[16px]" aria-hidden="true">add</span>
            {variable.token}
          </button>
        ))}
      </div>
      <p className="text-sm text-on-surface-variant">
        Cada socio recibe sus datos. <span className="font-mono">{'{nombre}'}</span> es quien lee el email: el socio o, si es menor, el familiar que recibe las notificaciones. <span className="font-mono">{'{socio}'}</span> es el nombre y apellido del socio.
      </p>
    </div>
  )
}
