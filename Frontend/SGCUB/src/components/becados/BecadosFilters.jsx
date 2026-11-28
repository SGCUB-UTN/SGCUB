import { useId, useMemo } from 'react'
import CategoryFilter from '../shared/CategoryFilter'
import ClearFiltersButton from '../shared/ClearFiltersButton'
import FilterSelect from '../shared/FilterSelect'
import { ALL_CATEGORIES } from '../shared/categoryFilters'
import { FILTER_CLASS } from '../shared/listFilters'
import { AFFILIATIONS, MODES, PLAYERS, SOCIOS, STATES } from './becadosReport'

const GROUP_CLASS = 'flex flex-wrap items-center gap-2 sm:pl-4 sm:border-l sm:border-outline-variant/40 sm:first:pl-0 sm:first:border-l-0'

function MonthField({ value, onChange }) {
  const id = useId()
  return (
    <div className="flex items-center gap-2 w-full sm:w-auto">
      <label htmlFor={id} className="text-base font-medium text-on-surface-variant whitespace-nowrap">Mes:</label>
      <input
        id={id}
        type="month"
        value={value}
        onChange={(event) => event.target.value && onChange(event.target.value)}
        className={`h-10 px-3 flex-1 sm:flex-none ${FILTER_CLASS}`}
      />
    </div>
  )
}

export default function BecadosFilters({ filters, onChange, onClear, canClear, categorias }) {
  const set = (field) => (event) => onChange({ [field]: event.target.value })
  const categoryOptions = useMemo(
    () => categorias
      .map((categoria) => ({ value: String(categoria.categoria_id), name: categoria.nombre, gender: categoria.genero ?? '' }))
      .sort((a, b) => a.name.localeCompare(b.name, 'es', { numeric: true })),
    [categorias],
  )

  const changeCategory = (value) => {
    if (value && value !== ALL_CATEGORIES) onChange({ tipo: PLAYERS, categoriaId: value })
    else onChange({ categoriaId: '' })
  }

  return (
    <div className="flex flex-wrap items-center gap-4" role="group" aria-label="Filtros del reporte">
      <div className={GROUP_CLASS}>
        <FilterSelect etiqueta="Becas:" className={FILTER_CLASS} value={filters.estado} onChange={set('estado')}>
          {STATES.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
        </FilterSelect>
        <MonthField value={filters.mes} onChange={(mes) => onChange({ mes })} />
      </div>

      <div className={GROUP_CLASS}>
        <FilterSelect
          etiqueta="Quiénes:"
          className={FILTER_CLASS}
          value={filters.tipo}
          onChange={(event) => onChange({ tipo: event.target.value, categoriaId: '' })}
        >
          {AFFILIATIONS.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
        </FilterSelect>
        {filters.tipo !== SOCIOS && (
          <CategoryFilter
            value={filters.categoriaId || ALL_CATEGORIES}
            categories={categoryOptions}
            hasUncategorized={false}
            genderGroups={false}
            onChange={changeCategory}
          />
        )}
      </div>

      <div className={GROUP_CLASS}>
        <FilterSelect etiqueta="Descuento:" className={FILTER_CLASS} value={filters.modalidad} onChange={set('modalidad')}>
          {MODES.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
        </FilterSelect>
        <ClearFiltersButton onClick={onClear} visible={canClear} />
      </div>
    </div>
  )
}
