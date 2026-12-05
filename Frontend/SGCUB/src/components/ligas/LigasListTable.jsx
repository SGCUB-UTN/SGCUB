import { useNavigate } from 'react-router-dom'
import DataTable from '../shared/DataTable'
import RowIconButton, { RowIcon } from '../shared/RowIconButton'
import SortableHeader from '../shared/SortableHeader'
import TableMessageRow from '../shared/TableMessageRow'
import useLigaDownloads from '../../hooks/useLigaDownloads'
import useOrdenTabla from '../../hooks/useOrdenTabla'

const SORT_VALUES = {
  name: (liga) => liga.nombre,
  jugadores: (liga) => liga.cantidad_jugadores,
}
const INITIAL_SORT = { columna: 'name', direccion: 'asc' }
const COLUMN_COUNT = 3

function LigasListTable({ ligas, isLoading, error, emptyText }) {
  const navigate = useNavigate()
  const { ordenadas: sorted, orden: sort, ordenarPor: sortBy } = useOrdenTabla(ligas, SORT_VALUES, INITIAL_SORT)
  const {
    isDownloadingPlanillas,
    isDownloadingDocumentacion,
    downloadPlanillas,
    downloadDocumentacion,
  } = useLigaDownloads()

  return (
    <DataTable
      className="bg-surface-container-lowest border border-outline-variant/30 rounded-lg shadow-sm"
      headerCase="title"
      tableClassName="table-fixed min-w-[500px]"
      headers={(
        <>
          <SortableHeader className="py-3 px-4 pl-6" etiqueta="Liga" columna="name" orden={sort} onOrdenar={sortBy} />
          <SortableHeader className="py-3 px-4 w-32 text-center" etiqueta="Jugadores" columna="jugadores" orden={sort} onOrdenar={sortBy} />
          <th className="py-3 px-4 pr-6 w-28 text-right" scope="col">Acciones</th>
        </>
      )}
    >
      <TableMessageRow
        colSpan={COLUMN_COUNT}
        isLoading={isLoading}
        isEmpty={sorted.length === 0}
        error={error}
        loadingText="Cargando ligas..."
        errorText="No se pudieron cargar las ligas."
        emptyText={emptyText}
      />

      {!isLoading && sorted.map((liga) => (
        <tr
          key={liga.liga_id}
          onClick={() => navigate(`/padron/ligas/${liga.liga_id}`)}
          className="hover:bg-surface-container-low/80 transition-colors cursor-pointer"
        >
          <td className="py-3 px-4 pl-6 font-medium text-on-surface text-base">
            {liga.nombre}
            {liga.abreviatura && <span className="ml-1.5 font-normal text-on-surface-variant">({liga.abreviatura})</span>}
          </td>
          <td className="py-3 px-4 text-center font-bold text-on-surface-variant">{liga.cantidad_jugadores ?? '—'}</td>
          <td className="py-3 px-4 pr-6">
            <div className="flex items-center justify-end gap-1.5">
              <RowIconButton
                tone="primary"
                label={`Descargar planillas de jugadores de ${liga.nombre}`}
                disabledReason={!liga.cantidad_jugadores ? 'Sin jugadores en esta liga' : undefined}
                busy={isDownloadingPlanillas({ liga })}
                onClick={() => downloadPlanillas({ liga })}
              >
                <RowIcon name="description" />
              </RowIconButton>
              <RowIconButton
                tone="neutral"
                label={`Descargar documentación (ZIP) de ${liga.nombre}`}
                disabledReason={!liga.tiene_documentacion ? 'No hay documentos ni fotos cargadas en esta liga' : undefined}
                busy={isDownloadingDocumentacion({ liga })}
                onClick={() => downloadDocumentacion({ liga })}
              >
                <RowIcon name="folder_zip" />
              </RowIconButton>
            </div>
          </td>
        </tr>
      ))}
    </DataTable>
  )
}

export default LigasListTable
