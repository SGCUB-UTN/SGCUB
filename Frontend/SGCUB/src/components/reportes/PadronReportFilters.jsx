import { useState } from 'react'
import CategoryFilter from '../shared/CategoryFilter'
import SegmentedControl from '../shared/SegmentedControl'
import { TEXT_BUTTON_CLASS } from '../shared/textButton'
import { PrimaryButton, SecondaryButton } from '../personas/tabs/parts'
import AgeFilter from './AgeFilter'
import MultiFilter, { SingleFilter } from './MultiFilter'
import {
  DOCUMENTATION_OPTIONS,
  EDUCATION_OPTIONS,
  ENTITY_OPTIONS,
  INITIAL_FILTERS,
  SENIORITY_OPTIONS,
  STATUS_OPTIONS,
  VACCINATION_OPTIONS,
  extraFilterCount,
} from './reportFilters'
import { COVERAGE_PREFIX, NAME_PREFIX, withoutPrefix } from './useFilterOptions'

function FilterGroup({ icon, title, children }) {
  return (
    <div role="group" aria-label={title} className="flex flex-col gap-2 min-w-0 p-3 rounded-lg border border-outline-variant/30 bg-surface-container-low/40">
      <p className="flex items-center gap-2 pb-1 text-sm font-semibold text-on-surface-variant">
        <span className="material-symbols-outlined text-primary" style={{ fontSize: 18 }} aria-hidden="true">{icon}</span>
        {title}
      </p>
      {children}
    </div>
  )
}

export default function PadronReportFilters({ filters, options, onChange, onApply, onClear, canApply, canClear }) {
  const extraCount = extraFilterCount(filters)
  const [moreOpen, setMoreOpen] = useState(extraCount > 0)
  const healthInsuranceValue = [
    ...filters.coverage.map((value) => `${COVERAGE_PREFIX}${value}`),
    ...filters.health_insurance.map((value) => `${NAME_PREFIX}${value}`),
  ]
  const invalidAges = filters.age_min !== '' && filters.age_max !== '' && Number(filters.age_min) > Number(filters.age_max)

  const multi = (name, label, choices, allLabel) => (
    <MultiFilter label={label} options={choices} value={filters[name]} onChange={(value) => onChange({ [name]: value })} allLabel={allLabel} />
  )

  return (
    <form
      className="flex flex-col gap-4"
      aria-label="Filtros del reporte"
      onSubmit={(event) => {
        event.preventDefault()
        if (canApply && !invalidAges) onApply()
      }}
    >
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-base font-medium text-on-surface-variant">Quiénes:</span>
          <SegmentedControl label="Quiénes" options={ENTITY_OPTIONS} value={filters.entity} onChange={(entity) => onChange({ entity })} />
        </div>
        <div className="w-full sm:w-52">
          <SingleFilter
            label="Estado"
            options={STATUS_OPTIONS}
            value={filters.status}
            defaultValue={INITIAL_FILTERS.status}
            onChange={(status) => onChange({ status })}
          />
        </div>
        <div className="w-full sm:w-60">
          <AgeFilter filters={filters} onChange={onChange} />
        </div>
        <button
          type="button"
          onClick={() => setMoreOpen((current) => !current)}
          aria-expanded={moreOpen}
          aria-controls="padron-more-filters"
          className={`${TEXT_BUTTON_CLASS} h-10 text-base whitespace-nowrap`}
        >
          <span className="material-symbols-outlined text-[20px]" aria-hidden="true">{moreOpen ? 'expand_less' : 'tune'}</span>
          {moreOpen ? 'Menos filtros' : 'Más filtros'}
          {!moreOpen && extraCount > 0 && <span className="tabular-nums">({extraCount} en uso)</span>}
        </button>
      </div>

      {moreOpen && (
        <div id="padron-more-filters" className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <FilterGroup icon="person" title="Datos personales">
            {multi('gender', 'Género', options.gender)}
            {multi('education', 'Nivel educativo', EDUCATION_OPTIONS)}
            {multi('locality', 'Localidad', options.locality, 'Todas')}
          </FilterGroup>

          <FilterGroup icon="medical_services" title="Salud">
            <MultiFilter
              label="Obra social"
              options={options.healthInsurance}
              value={healthInsuranceValue}
              onChange={(value) => onChange({ coverage: withoutPrefix(value, COVERAGE_PREFIX), health_insurance: withoutPrefix(value, NAME_PREFIX) })}
              allLabel="Todas"
              width={300}
            />
            {multi('vaccination', 'Vacunación', VACCINATION_OPTIONS)}
          </FilterGroup>

          <FilterGroup icon="badge" title="Administrativos">
            {multi('seniority', 'Antigüedad', SENIORITY_OPTIONS, 'Todas')}
            {multi('documentation', 'Documentación', DOCUMENTATION_OPTIONS)}
          </FilterGroup>

          <FilterGroup icon="sports_soccer" title="Deportivos">
            <CategoryFilter
              value={filters.category}
              categories={options.category}
              hasUncategorized={false}
              fullWidth
              multiple
              onChange={(category) => onChange({ category })}
            />
            {multi('league', 'Liga', options.league, 'Todas')}
          </FilterGroup>
        </div>
      )}

      <div className="flex flex-wrap items-center justify-end gap-2 pt-3 border-t border-outline-variant/30">
        <SecondaryButton icon="filter_alt_off" onClick={onClear} disabled={!canClear}>Limpiar</SecondaryButton>
        <PrimaryButton type="submit" icon="filter_alt" disabled={!canApply || invalidAges}>Aplicar filtros</PrimaryButton>
      </div>
    </form>
  )
}
