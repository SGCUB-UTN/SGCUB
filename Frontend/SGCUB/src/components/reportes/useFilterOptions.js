import { useEffect, useMemo, useState } from 'react'
import { getObrasSociales } from '../../api/personasConfig'
import useCategorias from '../../hooks/useCategorias'
import useGeneros from '../../hooks/useGeneros'
import useLigas from '../../hooks/useLigas'
import useLocalidades from '../../hooks/useLocalidades'
import { COVERAGE_OPTIONS } from './reportFilters'

export const COVERAGE_PREFIX = 'coverage:'
export const NAME_PREFIX = 'name:'

const byLabel = (first, second) => first.label.localeCompare(second.label, 'es', { numeric: true })

const categoryOptionsOf = (categorias) => categorias
  .map((categoria) => ({ value: String(categoria.categoria_id), name: categoria.nombre, gender: categoria.genero ?? '' }))
  .sort((first, second) => first.name.localeCompare(second.name, 'es', { numeric: true }))

const healthInsuranceOptionsOf = (obrasSociales) => [
  ...COVERAGE_OPTIONS.map((option) => ({ value: `${COVERAGE_PREFIX}${option.value}`, label: option.label, group: 'Cobertura' })),
  ...obrasSociales
    .map((obra) => ({ value: `${NAME_PREFIX}${obra.nombre.toLowerCase()}`, label: obra.nombre, group: 'Obras sociales' }))
    .sort(byLabel),
]

export const withoutPrefix = (values, prefix) => values.filter((value) => value.startsWith(prefix)).map((value) => value.slice(prefix.length))

function useObrasSociales() {
  const [obrasSociales, setObrasSociales] = useState([])
  useEffect(() => {
    let active = true
    getObrasSociales()
      .then((received) => active && setObrasSociales(received))
      .catch(() => active && setObrasSociales([]))
    return () => { active = false }
  }, [])
  return obrasSociales
}

export default function useFilterOptions() {
  const { localidades } = useLocalidades()
  const { generos } = useGeneros()
  const { categorias } = useCategorias()
  const ligas = useLigas()
  const obrasSociales = useObrasSociales()

  return {
    locality: useMemo(
      () => localidades.map((localidad) => ({ value: String(localidad.localidad_id), label: localidad.nombre })).sort(byLabel),
      [localidades],
    ),
    gender: useMemo(() => generos.map((genero) => ({ value: String(genero.genero_id), label: genero.nombre })), [generos]),
    category: useMemo(() => categoryOptionsOf(categorias), [categorias]),
    league: useMemo(() => ligas.map((liga) => ({ value: String(liga.liga_id), label: liga.nombre })).sort(byLabel), [ligas]),
    healthInsurance: useMemo(() => healthInsuranceOptionsOf(obrasSociales), [obrasSociales]),
  }
}
