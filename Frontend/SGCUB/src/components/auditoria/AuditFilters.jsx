import { useEffect, useId, useState } from 'react'
import ClearFiltersButton from '../shared/ClearFiltersButton'
import FilterSelect from '../shared/FilterSelect'
import TableSearchInput from '../shared/TableSearchInput'
import { FILTER_CLASS } from '../shared/listFilters'
import { CUSTOM_PERIOD, PERIODS, actionsFor } from './filterParams'

const LABEL_CLASS = 'w-20 shrink-0'
const FIELD_WIDTH = 'sm:w-full'
const SEARCH_DELAY_MS = 400

function FilterGroup({ title, children }) {
  const id = useId()
  return (
    <div role="group" aria-labelledby={id} className="flex flex-col gap-3 min-w-0">
      <p id={id} className="text-sm font-semibold uppercase tracking-wider text-on-surface-variant">{title}</p>
      {children}
    </div>
  )
}

function DateField({ label, value, min, max, onChange }) {
  const id = useId()
  return (
    <div className="flex items-center gap-2 w-full">
      <label htmlFor={id} className={`text-base font-medium text-on-surface-variant whitespace-nowrap ${LABEL_CLASS}`}>{label}</label>
      <input
        id={id}
        type="date"
        value={value}
        min={min}
        max={max}
        onChange={(event) => onChange(event.target.value)}
        className={`h-10 px-3 flex-1 min-w-0 ${FILTER_CLASS}`}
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
      className="sm:flex-1 sm:max-w-xl"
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

function Select({ etiqueta, value, onChange, children }) {
  return (
    <FilterSelect etiqueta={etiqueta} labelClassName={LABEL_CLASS} width={FIELD_WIDTH} className={FILTER_CLASS} value={value} onChange={onChange}>
      {children}
    </FilterSelect>
  )
}

function SocioChip({ name, onRemove }) {
  return (
    <span className="self-start inline-flex items-center gap-1 h-10 max-w-full pl-3 pr-1 rounded-full border border-outline-variant/50 bg-surface-container-high text-base text-on-surface">
      <span className="truncate">Socio: {name}</span>
      <button
        type="button"
        onClick={onRemove}
        aria-label="Quitar el filtro de socio"
        className="w-8 h-8 shrink-0 inline-flex items-center justify-center rounded-full text-on-surface-variant hover:bg-surface-container-highest hover:text-on-surface cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60"
      >
        <span className="material-symbols-outlined" style={{ fontSize: 18 }} aria-hidden="true">close</span>
      </button>
    </span>
  )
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
    <div className="flex flex-col gap-6" role="group" aria-label="Filtros de la auditoría">
      <div className="flex items-center gap-3">
        <SearchField value={filters.q} onChange={(q) => onChange({ q })} />
        <div className="ml-auto">
          <ClearFiltersButton onClick={onClear} visible={canClear} />
        </div>
      </div>

      <div className="grid gap-x-10 gap-y-6 md:grid-cols-2 lg:grid-cols-3">
        <FilterGroup title="Cuándo">
          <Select etiqueta="Período:" value={filters.periodo} onChange={set('periodo')}>
            {PERIODS.map((periodo) => <option key={periodo.value} value={periodo.value}>{periodo.label}</option>)}
          </Select>
          {filters.periodo === CUSTOM_PERIOD && (
            <>
              <DateField label="Desde:" value={filters.desde} max={filters.hasta || undefined} onChange={(desde) => onChange({ desde })} />
              <DateField label="Hasta:" value={filters.hasta} min={filters.desde || undefined} onChange={(hasta) => onChange({ hasta })} />
            </>
          )}
        </FilterGroup>

        <FilterGroup title="Qué">
          <Select etiqueta="Módulo:" value={filters.modulo} onChange={changeModule}>
            <option value="">Todos</option>
            {opciones.modulos.map((modulo) => <option key={modulo.valor} value={modulo.valor}>{modulo.nombre}</option>)}
          </Select>
          <Select etiqueta="Acción:" value={filters.accion} onChange={set('accion')}>
            <option value="">Todas</option>
            <ActionOptions opciones={opciones} modulo={filters.modulo} />
          </Select>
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
              <span id={`${automaticId}-ayuda`} className="text-sm text-on-surface-variant">Cuotas, recargos por mora y becas que terminan.</span>
            </div>
          </div>
        </FilterGroup>

        <FilterGroup title="Quién">
          <Select etiqueta="Usuario:" value={filters.usuario} onChange={set('usuario')}>
            <option value="">Cualquiera</option>
            <UserOptions usuarios={opciones.usuarios} />
          </Select>
          <Select etiqueta="Autorizó:" value={filters.autorizante} onChange={set('autorizante')}>
            <option value="">Cualquiera</option>
            <UserOptions usuarios={opciones.usuarios} />
          </Select>
          {filters.socio && <SocioChip name={socioName || `#${filters.socio}`} onRemove={() => onChange({ socio: '' })} />}
        </FilterGroup>
      </div>
    </div>
  )
}
