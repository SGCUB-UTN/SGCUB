import { STATUS_COLORS } from './reportCharts'

const PLAYERS_ONLY = 'Solo jugadores.'

export const DIMENSIONS = [
  { value: 'roles', label: 'Rol' },
  { value: 'gender', label: 'Género' },
  { value: 'age_ranges', label: 'Rango de edad' },
  { value: 'seniority', label: 'Antigüedad como socio', caption: 'Solo socios.', empty: 'No hay socios en el resultado.' },
  { value: 'localities', label: 'Localidad' },
  { value: 'categories', label: 'Categoría', caption: 'Una persona puede estar en más de una categoría, por eso los porcentajes pueden sumar más de 100 %.', overTotal: true, empty: 'Nadie del resultado tiene categoría asignada.' },
  { value: 'leagues', label: 'Liga', caption: 'Solo jugadores. Un jugador puede estar en más de una liga, por eso los porcentajes pueden sumar más de 100 %.', overPlayers: true, empty: 'No hay jugadores en el resultado.' },
  { value: 'education', label: 'Nivel educativo', caption: PLAYERS_ONLY, hideEmpty: true, empty: 'No hay jugadores en el resultado.' },
  { value: 'health_insurance', label: 'Obra social', caption: PLAYERS_ONLY, empty: 'No hay jugadores en el resultado.' },
  { value: 'vaccination', label: 'Vacunación', caption: PLAYERS_ONLY, colors: STATUS_COLORS.vaccination, empty: 'No hay jugadores en el resultado.' },
  { value: 'documentation', label: 'Estado documental', caption: 'Jugadores y docentes activos.', colors: STATUS_COLORS.documentation, empty: 'No hay jugadores ni docentes activos en el resultado.' },
]

export const DEFAULT_DIMENSION = DIMENSIONS[0].value

export const dimensionOf = (value) => DIMENSIONS.find((dimension) => dimension.value === value) ?? DIMENSIONS[0]
