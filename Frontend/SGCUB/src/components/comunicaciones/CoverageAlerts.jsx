export default function CoverageAlerts({ validCount = 0, totalCount = 0, excludedCount = 0, onOpenExcluded }) {
  if (totalCount === 0) {
    return (
      <div className="p-3.5 rounded-lg bg-surface-container-low border border-outline-variant/40 flex items-center gap-2.5 text-base text-on-surface-variant">
        <span className="material-symbols-outlined text-[18px] text-on-surface-variant" aria-hidden="true">
          info
        </span>
        <span>Seleccioná al menos una categoría o destinatario para calcular el alcance del envío.</span>
      </div>
    )
  }

  return (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
      <div className="p-3.5 rounded-lg bg-primary/6 border border-primary/25 flex items-start gap-3">
        <span className="material-symbols-outlined text-[20px] text-primary shrink-0 mt-0.5" aria-hidden="true">
          verified
        </span>
        <p className="text-base leading-relaxed font-semibold text-on-surface">
          {validCount} de {totalCount}{' '}
          {totalCount === 1 ? 'destinatario recibe' : 'destinatarios reciben'} el email
        </p>
      </div>

      {excludedCount > 0 ? (
        <div className="p-3.5 rounded-lg bg-amber-50 border border-amber-200 flex items-start justify-between gap-3">
          <div className="flex items-start gap-2.5">
            <span className="material-symbols-outlined text-[20px] text-amber-700 shrink-0 mt-0.5" aria-hidden="true">
              warning
            </span>
            <div className="text-base leading-relaxed">
              <p className="font-semibold text-on-surface">
                {excludedCount} {excludedCount === 1 ? 'socio sin email' : 'socios sin email'}
              </p>
              <p className="text-on-surface-variant mt-0.5">No reciben el comunicado.</p>
            </div>
          </div>
          {onOpenExcluded && (
            <button
              type="button"
              onClick={onOpenExcluded}
              className="text-base font-semibold text-primary hover:underline shrink-0 cursor-pointer"
            >
              Ver quiénes
            </button>
          )}
        </div>
      ) : (
        <div className="p-3.5 rounded-lg bg-emerald-50 border border-emerald-200 flex items-center gap-2.5 text-base text-on-surface">
          <span className="material-symbols-outlined text-[20px] text-emerald-700 shrink-0" aria-hidden="true">
            check_circle
          </span>
          <span>Todos los destinatarios tienen un email cargado.</span>
        </div>
      )}
    </div>
  )
}
