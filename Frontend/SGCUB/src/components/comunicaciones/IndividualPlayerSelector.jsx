import { useMemo, useState } from 'react'
import { formatDni } from '../personas/format'
import TableSearchInput from '../shared/TableSearchInput'
import { mailContactOf } from './mailContacts'

export default function IndividualPlayerSelector({ socios = [], selectedSocio, onSelectSocio, mailContacts }) {
  const [searchQuery, setSearchQuery] = useState('')

  const filteredSocios = useMemo(() => {
    const query = searchQuery.trim().toLowerCase()
    if (!query) return []
    return socios
      .filter((s) => {
        const nombreCompleto = `${s.nombre || ''} ${s.apellido || ''}`.toLowerCase()
        const dni = String(s.dni || '').toLowerCase()
        const nro = String(s.numero_socio || '').toLowerCase()
        return nombreCompleto.includes(query) || dni.includes(query) || nro.includes(query)
      })
      .slice(0, 8)
  }, [socios, searchQuery])

  const contactEmail = selectedSocio ? mailContactOf(selectedSocio, mailContacts) : ''

  const handleSelect = (socio) => {
    onSelectSocio(socio)
    setSearchQuery('')
  }

  return (
    <div className="border border-outline-variant/40 rounded-lg bg-surface-container-lowest p-4 flex flex-col gap-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h4 className="text-base font-semibold text-on-surface">Destinatario individual</h4>
          <p className="text-sm text-on-surface-variant">
            Buscá al socio o jugador por nombre, apellido, DNI o número de socio.
          </p>
        </div>
        <TableSearchInput
          value={searchQuery}
          onChange={setSearchQuery}
          placeholder="Buscar por nombre, DNI o N° socio..."
          className="w-full sm:w-80"
        />
      </div>

      {searchQuery.trim() && (
        <div className="border border-outline-variant/50 rounded-lg bg-surface-container-lowest divide-y divide-outline-variant/30 max-h-60 overflow-y-auto shadow-xs">
          {filteredSocios.length === 0 ? (
            <p className="p-4 text-center text-base text-on-surface-variant">
              No se encontraron socios para "{searchQuery}".
            </p>
          ) : (
            filteredSocios.map((s) => {
              const hasEmail = Boolean(mailContactOf(s, mailContacts))
              return (
                <button
                  key={s.socio_id || s.id}
                  type="button"
                  onClick={() => handleSelect(s)}
                  className="w-full px-4 py-2.5 text-left hover:bg-surface-container-low flex items-center justify-between gap-3 transition-colors cursor-pointer"
                >
                  <div className="min-w-0">
                    <p className="text-base font-semibold text-on-surface truncate">
                      {s.nombre} {s.apellido}
                    </p>
                    <p className="text-sm text-on-surface-variant">
                      DNI {formatDni(s.dni)}
                      {s.numero_socio ? ` · Socio #${s.numero_socio}` : ''}
                    </p>
                  </div>
                  {!hasEmail && (
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium bg-amber-50 text-amber-700 shrink-0">
                      <span className="material-symbols-outlined text-[14px]" aria-hidden="true">warning</span>
                      Sin email
                    </span>
                  )}
                </button>
              )
            })
          )}
        </div>
      )}

      {selectedSocio ? (
        <div className="p-4 rounded-lg bg-surface-container-low border border-outline-variant/40 flex flex-col gap-3">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0">
              <span className="w-10 h-10 rounded-full bg-primary/12 text-primary font-bold text-sm flex items-center justify-center shrink-0">
                {(selectedSocio.nombre?.[0] || '') + (selectedSocio.apellido?.[0] || '')}
              </span>
              <div className="min-w-0">
                <p className="text-base font-bold text-on-surface truncate">
                  {selectedSocio.nombre} {selectedSocio.apellido}
                </p>
                <p className="text-sm text-on-surface-variant">
                  DNI {formatDni(selectedSocio.dni)}
                  {selectedSocio.numero_socio ? ` · Socio #${selectedSocio.numero_socio}` : ''}
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => onSelectSocio(null)}
              aria-label={`Quitar a ${selectedSocio.nombre} ${selectedSocio.apellido} como destinatario`}
              title="Quitar destinatario"
              className="w-9 h-9 shrink-0 rounded-lg flex items-center justify-center text-on-surface-variant hover:bg-surface-container hover:text-error transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60"
            >
              <span className="material-symbols-outlined text-[20px]" aria-hidden="true">close</span>
            </button>
          </div>

          <p className="flex items-center gap-2 pt-3 border-t border-outline-variant/30 text-base">
            <span
              className={`material-symbols-outlined text-[20px] shrink-0 ${contactEmail ? 'text-primary' : 'text-amber-700'}`}
              aria-hidden="true"
            >
              {contactEmail ? 'mail' : 'warning'}
            </span>
            {contactEmail ? (
              <span className="min-w-0 truncate text-on-surface">
                Se envía a <strong className="font-semibold">{contactEmail}</strong>
              </span>
            ) : (
              <span className="text-on-surface">No tiene un email cargado: no puede recibir el comunicado.</span>
            )}
          </p>
        </div>
      ) : (
        <div className="py-5 px-4 rounded-lg border border-dashed border-outline-variant/50 text-center text-base text-on-surface-variant">
          Todavía no seleccionaste ningún socio destinatario. Usá el buscador superior para elegirlo.
        </div>
      )}
    </div>
  )
}
