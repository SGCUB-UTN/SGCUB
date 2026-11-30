import { GENDERS } from '../shared/categoryFilters'
import {
  AGE_RANGE_OPTIONS,
  COVERAGE_OPTIONS,
  DOCUMENTATION_OPTIONS,
  EDUCATION_OPTIONS,
  ENTITY_OPTIONS,
  INITIAL_FILTERS,
  SENIORITY_OPTIONS,
  STATUS_OPTIONS,
  VACCINATION_OPTIONS,
} from './reportFilters'

const GENDER_PREFIX = 'gender:'

const labelsOf = (values, options) => values.map((value) => options.find((option) => String(option.value) === String(value))?.label ?? value)

const categoryLabel = (value, categories) => {
  if (value.startsWith(GENDER_PREFIX)) return GENDERS.find((gender) => gender.value === value.slice(GENDER_PREFIX.length))?.allLabel ?? value
  return categories.find((category) => category.value === value)?.name ?? value
}

const ageText = (low, high) => {
  if (low !== '' && high !== '') return `de ${low} a ${high} años`
  if (low !== '') return `desde ${low} años`
  return `hasta ${high} años`
}

const capitalized = (text) => text.charAt(0).toUpperCase() + text.slice(1)

function appliedChips(filters, options) {
  const chips = []
  const add = (key, label, values, reset) => chips.push({ key, text: `${label}: ${values.join(', ')}`, reset })
  if (filters.entity !== INITIAL_FILTERS.entity) add('entity', 'Quiénes', labelsOf([filters.entity], ENTITY_OPTIONS), { entity: INITIAL_FILTERS.entity })
  if (filters.status !== INITIAL_FILTERS.status) add('status', 'Estado', labelsOf([filters.status], STATUS_OPTIONS), { status: INITIAL_FILTERS.status })
  if (filters.age_range.length) add('age_range', 'Edad', labelsOf(filters.age_range, AGE_RANGE_OPTIONS), { age_range: [] })
  if (filters.age_min !== '' || filters.age_max !== '') add('age_limits', 'Edad', [ageText(filters.age_min, filters.age_max)], { age_min: '', age_max: '' })
  if (filters.gender.length) add('gender', 'Género', labelsOf(filters.gender, options.gender), { gender: [] })
  if (filters.education.length) add('education', 'Nivel educativo', labelsOf(filters.education, EDUCATION_OPTIONS), { education: [] })
  if (filters.locality.length) add('locality', 'Localidad', labelsOf(filters.locality, options.locality), { locality: [] })
  if (filters.coverage.length || filters.health_insurance.length) {
    add('health', 'Obra social', [...labelsOf(filters.coverage, COVERAGE_OPTIONS), ...filters.health_insurance.map(capitalized)], { coverage: [], health_insurance: [] })
  }
  if (filters.vaccination.length) add('vaccination', 'Vacunación', labelsOf(filters.vaccination, VACCINATION_OPTIONS), { vaccination: [] })
  if (filters.seniority.length) add('seniority', 'Antigüedad', labelsOf(filters.seniority, SENIORITY_OPTIONS), { seniority: [] })
  if (filters.documentation.length) add('documentation', 'Documentación', labelsOf(filters.documentation, DOCUMENTATION_OPTIONS), { documentation: [] })
  if (filters.category.length) add('category', 'Categoría', filters.category.map((value) => categoryLabel(value, options.category)), { category: [] })
  if (filters.league.length) add('league', 'Liga', labelsOf(filters.league, options.league), { league: [] })
  return chips
}

export default function AppliedFilterChips({ filters, options, onRemove }) {
  const chips = appliedChips(filters, options)
  if (!chips.length) return <p className="text-base text-on-surface-variant">Sin filtros: se muestran todas las personas activas.</p>
  return (
    <ul className="flex flex-wrap items-center gap-2" aria-label="Filtros aplicados">
      {chips.map((chip) => (
        <li key={chip.key}>
          <button
            type="button"
            onClick={() => onRemove(chip.reset)}
            title={`Quitar el filtro ${chip.text}`}
            className="inline-flex items-center gap-1.5 min-h-9 max-w-full pl-3 pr-2 py-1 rounded-full border border-primary/30 bg-primary/5 text-base text-on-surface text-left cursor-pointer transition-colors hover:bg-primary/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60"
          >
            <span className="min-w-0">{chip.text}</span>
            <span className="material-symbols-outlined text-[18px] text-on-surface-variant shrink-0" aria-hidden="true">close</span>
            <span className="sr-only">Quitar filtro</span>
          </button>
        </li>
      ))}
    </ul>
  )
}
