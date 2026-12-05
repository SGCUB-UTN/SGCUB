import { useEffect, useId, useState } from 'react'
import ClearFiltersButton from '../shared/ClearFiltersButton'
import FilterSelect from '../shared/FilterSelect'
import SegmentedControl from '../shared/SegmentedControl'
import TableSearchInput from '../shared/TableSearchInput'
import { FILTER_CLASS } from '../shared/listFilters'
import { CUSTOM_PERIOD, PERIODS, actionsFor } from './filterParams'

const GROUP_CLASS = 'flex flex-wrap items-center gap-x-4 gap-y-3'
const SEARCH_DELAY_MS = 400

function DateField({ label, value, min, max, onChange }) {
  const id = useId()
  return (
    <div className="flex items-center gap-2 w-full sm:w-auto">
      <label htmlFor={id} className="text-base font-medium text-on-surface-variant whitespace-nowrap">{label}</label>
      <input
        id={id}
        type="date"
        value={value}
        min={min}
        max={max}
        onChange={(event) => onChange(event.target.value)}
        className={`h-10 px-3 flex-1 sm:flex-none ${FILTER_CLASS}`}
      />
    </div>
  )
}

function SearchField({ value, onChange }) {
  const [text, setText] = useState(value)
  const [synced, setSynced] = useState(value)
  if (value !== synced) {
    setSynced(value)
    setText(value)
  }

  useEffect(() => {
    if (text.trim() === value) return undefined
    const timer = setTimeout(() => onChange(text.trim()), SEARCH_DELAY_MS)
    return () => clearTimeout(timer)
  }, [text, value, onChange])

  return (
    <TableSearchInput
      value={text}
      onChange={setText}
      placeholder="Socio, DNI, motivo o comprobante"
      label="Buscar en la auditoría"
      className="sm:flex-1 sm:min-w-[18rem] sm:max-w-md"
    />
  )
}

function UserOptions({ usuarios }) {
  return usuarios.map((usuario) => (
    <option key={usuario.id} value={String(usuario.id)}>
      {usuario.activo ? usuario.nombre : `${usuario.nombre} (dado de baja)`}
    </option>
  ))
}

function ActionOptions({ opciones, modulo }) {
  const acciones = actionsFor(opciones.acciones, modulo)
  if (modulo) return acciones.map((accion) => <option key={accion.valor} value={accion.valor}>{accion.nombre}</option>)
  return opciones.modulos.map((grupo) => (
    <optgroup key={grupo.valor} label={grupo.nombre}>
      {actionsFor(acciones, grupo.valor).map((accion) => <option key={accion.valor} value={accion.valor}>{accion.nombre}</option>)}
    </optgroup>
  ))
}

export default function AuditFilters({ filters, opciones, socioName, onChange, onClear, canClear }) {
  const automaticId = useId()
  const set = (field) => (event) => onChange({ [field]: event.target.value })

  const changeModule = (event) => {
    const modulo = event.target.value
    const keepsAction = opciones.acciones.some((accion) => accion.valor === filters.accion && (!modulo || accion.modulo === modulo))
    onChange({ modulo, accion: keepsAction ? filters.accion : '' })
  }

  return (
    <div className="flex flex-col gap-4" role="group" aria-label="Filtros de la auditoría">
      <div className={GROUP_CLASS}>
        <SegmentedControl
          label="Período"
          options={PERIODS}
          value={filters.periodo}
          onChange={(periodo) => onChange({ periodo })}
        />
        {filters.periodo === CUSTOM_PERIOD && (
          <div className={GROUP_CLASS}>
            <DateField label="Desde:" value={filters.desde} max={filters.hasta || undefined} onChange={(desde) => onChange({ desde })} />
            <DateField label="Hasta:" value={filters.hasta} min={filters.desde || undefined} onChange={(hasta) => onChange({ hasta })} />
          </div>
        )}
      </div>

      <div className={GROUP_CLASS}>
        <FilterSelect etiqueta="Módulo:" className={FILTER_CLASS} value={filters.modulo} onChange={changeModule}>
          <option value="">Todos</option>
          {opciones.modulos.map((modulo) => <option key={modulo.valor} value={modulo.valor}>{modulo.nombre}</option>)}
        </FilterSelect>
        <FilterSelect etiqueta="Acción:" className={`${FILTER_CLASS} sm:max-w-[18rem]`} value={filters.accion} onChange={set('accion')}>
          <option value="">Todas</option>
          <ActionOptions opciones={opciones} modulo={filters.modulo} />
        </FilterSelect>
        <FilterSelect etiqueta="Usuario:" className={FILTER_CLASS} value={filters.usuario} onChange={set('usuario')}>
          <option value="">Cualquiera</option>
          <UserOptions usuarios={opciones.usuarios} />
        </FilterSelect>
        <FilterSelect etiqueta="Autorizó:" className={FILTER_CLASS} value={filters.autorizante} onChange={set('autorizante')}>
          <option value="">Cualquiera</option>
          <UserOptions usuarios={opciones.usuarios} />
        </FilterSelect>
      </div>

      <div className={GROUP_CLASS}>
        <SearchField value={filters.q} onChange={(q) => onChange({ q })} />
        {filters.socio && (
          <span className="inline-flex items-center gap-1 h-10 pl-3 pr-1 rounded-full border border-outline-variant/50 bg-surface-container-high text-base text-on-surface">
            Socio: {socioName || `#${filters.socio}`}
            <button
              type="button"
              onClick={() => onChange({ socio: '' })}
              aria-label="Quitar el filtro de socio"
              className="w-8 h-8 inline-flex items-center justify-center rounded-full text-on-surface-variant hover:bg-surface-container-highest hover:text-on-surface cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60"
            >
              <span className="material-symbols-outlined" style={{ fontSize: 18 }} aria-hidden="true">close</span>
            </button>
          </span>
        )}
        <div className="flex items-start gap-2.5">
          <input
            id={automaticId}
            type="checkbox"
            checked={filters.automaticas}
            onChange={(event) => onChange({ automaticas: event.target.checked })}
            aria-describedby={`${automaticId}-ayuda`}
            className="mt-1 w-4 h-4 rounded accent-primary cursor-pointer shrink-0"
          />
          <div className="flex flex-col">
            <label htmlFor={automaticId} className="text-base text-on-surface cursor-pointer">Incluir acciones automáticas</label>
            <span id={`${automaticId}-ayuda`} className="text-sm text-on-surface-variant">Cuotas generadas, recargos por mora y becas que terminan.</span>
          </div>
        </div>
        <ClearFiltersButton onClick={onClear} visible={canClear} />
      </div>
    </div>
  )
}
