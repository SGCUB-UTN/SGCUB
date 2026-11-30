import { STATUS_COLORS } from './reportCharts'

const PLAYERS_ONLY = 'Solo jugadores.'
const NO_DATA = 'sin_datos'
const NO_DATA_LABEL = 'Sin datos'
const NO_HEALTH_INSURANCE = 'Sin obra social'

const same = (value, key) => String(value ?? NO_DATA) === key

const healthInsuranceOf = (row) => (row.coverage === null ? null : row.health_insurance || NO_HEALTH_INSURANCE)

export const DIMENSIONS = [
  { value: 'roles', label: 'Rol', match: (row, key) => same(row.role, key) },
  { value: 'gender', label: 'Género', match: (row, key) => same(row.gender_id, key), promote: (key) => (key === NO_DATA ? null : { gender: [key] }) },
  { value: 'age_ranges', label: 'Rango de edad', match: (row, key) => same(row.age_range, key), promote: (key) => ({ age_range: [key] }) },
  { value: 'seniority', label: 'Antigüedad como socio', match: (row, key) => row.seniority_range !== null && same(row.seniority_range, key), promote: (key) => ({ seniority: [key] }), caption: 'Solo socios.', empty: 'No hay socios en el resultado.' },
  {
    value: 'localities',
    label: 'Localidad',
    match: (row, key) => (row.locality || NO_DATA_LABEL) === key,
    promote: (key, options) => {
      const option = options.locality.find((locality) => locality.label === key)
      return option ? { locality: [option.value] } : null
    },
  },
  { value: 'categories', label: 'Categoría', match: (row, key) => row.categories.some((category) => String(category.id) === key), promote: (key) => ({ category: [key] }), caption: 'Una persona puede estar en más de una categoría, por eso los porcentajes pueden sumar más de 100 %.', overTotal: true, empty: 'Nadie del resultado tiene categoría asignada.' },
  { value: 'leagues', label: 'Liga', match: (row, key) => row.leagues !== null && (key === NO_DATA ? row.leagues.length === 0 : row.leagues.some((league) => String(league.id) === key)), promote: (key) => (key === NO_DATA ? null : { league: [key] }), caption: 'Solo jugadores. Un jugador puede estar en más de una liga, por eso los porcentajes pueden sumar más de 100 %.', overPlayers: true, empty: 'No hay jugadores en el resultado.' },
  { value: 'education', label: 'Nivel educativo', match: (row, key) => row.education !== null && same(row.education, key), promote: (key) => ({ education: [key] }), caption: PLAYERS_ONLY, hideEmpty: true, empty: 'No hay jugadores en el resultado.' },
  {
    value: 'health_insurance',
    label: 'Obra social',
    match: (row, key) => healthInsuranceOf(row) === key,
    promote: (key) => (key === NO_HEALTH_INSURANCE ? { coverage: ['sin'] } : { health_insurance: [key.toLowerCase()] }),
    caption: PLAYERS_ONLY, empty: 'No hay jugadores en el resultado.' },
  { value: 'vaccination', label: 'Vacunación', match: (row, key) => row.vaccination !== null && same(row.vaccination, key), promote: (key) => ({ vaccination: [key] }), caption: PLAYERS_ONLY, colors: STATUS_COLORS.vaccination, empty: 'No hay jugadores en el resultado.' },
  { value: 'documentation', label: 'Estado documental', match: (row, key) => same(row.documentation, key), promote: (key) => ({ documentation: [key] }), caption: 'Jugadores y docentes activos.', colors: STATUS_COLORS.documentation, empty: 'No hay jugadores ni docentes activos en el resultado.' },
]

export const DEFAULT_DIMENSION = DIMENSIONS[0].value

export const dimensionOf = (value) => DIMENSIONS.find((dimension) => dimension.value === value) ?? DIMENSIONS[0]
