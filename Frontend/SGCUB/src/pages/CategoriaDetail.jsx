import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import { getCategoria } from '../api/categorias'
import { deleteDocenteCategoria, docenteCategoriaByCategoria } from '../api/docenteCategoria'
import useCategoriaDownloads from '../hooks/useCategoriaDownloads'
import { getCargosDocente } from '../api/docentes'
import { getJugadoresByCategoria } from '../api/jugadores'
import AssignDocenteModal from '../components/categorias/AssignDocenteModal'
import CategoriaDocenteTable from '../components/categorias/CategoriaDocenteTable'
import CategoriaEmptyState from '../components/categorias/CategoriaEmptyState'
import CategoriaHeader from '../components/categorias/CategoriaHeader'
import CategoriaJugadoresTable from '../components/categorias/CategoriaJugadoresTable'
import ConfirmRemoveDocenteModal from '../components/categorias/ConfirmRemoveDocenteModal'
import { formatRangoEdad, GENERO_BADGE_CLASSES, getGeneroLabel, getTipoLabel } from '../components/categorias/categoriaFormat'
import { LoadingFile, ErrorFile } from '../components/personas/FileStatus'
import PersonTabs from '../components/personas/TabsNavPersonas'
import { PrimaryButton, TabHeader } from '../components/personas/tabs/parts'
import { getErrorMessage } from '../components/personas/format'
import useCategorias from '../hooks/useCategorias'
import useDocentes from '../hooks/useDocentes'

const fetchDetail = (id) => Promise.all([
  getCategoria(id),
  docenteCategoriaByCategoria(id),
  getJugadoresByCategoria(id).catch(() => null),
])

const ErrorAlert = ({ message }) => (
  <div className="bg-error-container text-on-error-container p-3 rounded-lg border border-error/30 flex items-center gap-2.5" role="alert">
    <span className="material-symbols-outlined text-error">error</span>
    <p className="text-base font-medium">{message}</p>
  </div>
)

function CategoriaDetail() {
  const { id } = useParams()
  const { docentes, editarDocente, recargarDocentes } = useDocentes()
  const { categorias } = useCategorias()
  const [cargos, setCargos] = useState([])

  const [detail, setDetail] = useState({ id: null, categoria: null, docenteCategorias: [], jugadores: null, error: null })
  const isLoading = detail.id !== id
  const { categoria, docenteCategorias, jugadores, error } = detail

  const [modalKey, setModalKey] = useState(0)
  const [isAssignOpen, setIsAssignOpen] = useState(false)
  const [removal, setRemoval] = useState({ opened: false, docenteCategoria: null })
  const {
    downloadingPlanillasId,
    downloadingZipId,
    downloadPlanillas,
    downloadDocumentacionZip,
  } = useCategoriaDownloads()
  const downloadingPlanillas = downloadingPlanillasId === categoria?.categoria_id
  const downloadingZip = downloadingZipId === categoria?.categoria_id

  useEffect(() => {
    let active = true
    fetchDetail(id)
      .then(([receivedCategoria, receivedDocenteCategorias, receivedJugadores]) => {
        if (active) {
          setDetail({
            id,
            categoria: receivedCategoria,
            docenteCategorias: receivedDocenteCategorias,
            jugadores: receivedJugadores,
            error: null,
          })
        }
      })
      .catch((requestError) => {
        if (active) {
          setDetail({
            id,
            categoria: null,
            docenteCategorias: [],
            jugadores: null,
            error: getErrorMessage(requestError, 'No se pudo cargar la información de la categoría.'),
          })
        }
      })
    return () => { active = false }
  }, [id])

  useEffect(() => {
    let active = true
    getCargosDocente()
      .then((receivedCargos) => active && setCargos(receivedCargos))
      .catch(() => active && setCargos([]))
    return () => { active = false }
  }, [])

  const openModal = (setOpened) => {
    setModalKey((key) => key + 1)
    setOpened(true)
  }

  const reloadDocenteCategorias = async () => {
    const receivedDocenteCategorias = await docenteCategoriaByCategoria(id)
    setDetail((current) => ({ ...current, docenteCategorias: receivedDocenteCategorias }))
  }

  const openRemoval = (docenteCategoria) => {
    setModalKey((key) => key + 1)
    setRemoval({ opened: true, docenteCategoria })
  }

  const handleAssignDocente = async (docente, asignaciones) => {
    await editarDocente(docente.docente_id, { asignaciones })
    await reloadDocenteCategorias()
  }

  const handleRemoveDocente = async () => {
    await deleteDocenteCategoria(removal.docenteCategoria.docente_categoria_id)
    await Promise.all([reloadDocenteCategorias(), recargarDocentes()])
  }

  if (isLoading) return <LoadingFile text="Cargando detalle de la categoría..." />
  if (error || !categoria) {
    return (
      <ErrorFile
        message={error || 'La categoría solicitada no existe.'}
        backTo="/padron/categorias"
        backText="Volver a categorías"
      />
    )
  }

  const tabs = [
    {
      id: 'jugadores',
      label: 'Jugadores',
      icon: 'groups',
      badge: { label: jugadores?.length ?? 0, tono: 'neutro' },
      content: (
        <div className="flex flex-col gap-4 min-w-0">
          <TabHeader
            title="Jugadores"
            description={`Total asignado a esta categoría: ${jugadores?.length ?? 0}`}
            actions={(
              <div className="flex items-center gap-2 flex-wrap">
                <span className="inline-flex" title={!jugadores?.length ? 'No hay jugadores en esta categoría' : 'Descargar planillas de los jugadores con apto vigente'}>
                  <button
                    type="button"
                    onClick={() => downloadPlanillas(categoria)}
                    disabled={downloadingPlanillas || !jugadores?.length}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded text-sm font-medium border border-outline-variant/40 hover:bg-surface-container-low text-primary transition-colors disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
                  >
                    <span className={`material-symbols-outlined text-[18px] ${downloadingPlanillas ? 'animate-spin' : ''}`}>
                      {downloadingPlanillas ? 'progress_activity' : 'description'}
                    </span>
                    <span>{downloadingPlanillas ? 'Descargando...' : 'Planillas de jugadores'}</span>
                  </button>
                </span>
                <span className="inline-flex" title={!jugadores?.length || !categoria?.tiene_documentacion ? 'No hay documentos ni fotos cargadas en esta categoría' : 'Descargar documentación de los jugadores en ZIP'}>
                  <button
                    type="button"
                    onClick={() => downloadDocumentacionZip(categoria)}
                    disabled={downloadingZip || !jugadores?.length || !categoria?.tiene_documentacion}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded text-sm font-medium border border-outline-variant/40 hover:bg-surface-container-low text-on-surface-variant transition-colors disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
                  >
                    <span className={`material-symbols-outlined text-[18px] ${downloadingZip ? 'animate-spin' : ''}`}>
                      {downloadingZip ? 'progress_activity' : 'folder_zip'}
                    </span>
                    <span>{downloadingZip ? 'Descargando...' : 'Documentación (ZIP)'}</span>
                  </button>
                </span>
              </div>
            )}
          />
          {!jugadores && <ErrorAlert message="No se pudieron cargar los jugadores de la categoría." />}
          {jugadores?.length === 0 && (
            <CategoriaEmptyState icon="groups" title="Sin jugadores" description="Todavía no hay jugadores en esta categoría." />
          )}
          {jugadores?.length > 0 && <CategoriaJugadoresTable jugadores={jugadores} categoriaNombre={categoria.nombre} />}
        </div>
      ),
    },
    {
      id: 'docentes',
      label: 'Docentes',
      icon: 'school',
      badge: { label: docenteCategorias.length, tono: 'neutro' },
      content: (
        <div className="flex flex-col gap-4 min-w-0">
          <TabHeader
            title="Docentes"
            description={`Total asignado a esta categoría: ${docenteCategorias.length}`}
            actions={(
              <PrimaryButton icon="person_add" onClick={() => openModal(setIsAssignOpen)}>
                Asignar docente
              </PrimaryButton>
            )}
          />
          {docenteCategorias.length === 0 ? (
            <CategoriaEmptyState icon="school" title="Sin docentes" description="Todavía no hay docentes asignados a esta categoría." />
          ) : (
            <CategoriaDocenteTable docenteCategorias={docenteCategorias} onRemove={openRemoval} />
          )}
        </div>
      ),
    },
  ]

  return (
    <div className="flex flex-col w-full pb-8">
      <CategoriaHeader
        breadcrumb={[
          { label: 'Categorías', to: '/padron/categorias' },
          { label: categoria.nombre },
        ]}
        title={categoria.nombre}
        badge={(
          <div className="flex items-center gap-1.5 flex-wrap">
            {GENERO_BADGE_CLASSES[categoria.genero] && (
              <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-sm font-semibold ${GENERO_BADGE_CLASSES[categoria.genero]}`}>
                {getGeneroLabel(categoria.genero)}
              </span>
            )}
            {categoria.exenta_cuota && (
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full border text-sm font-semibold whitespace-nowrap bg-emerald-50 text-emerald-700 border-emerald-200">
                <span className="material-symbols-outlined text-[16px]" aria-hidden="true">money_off</span>
                Exenta de pago
              </span>
            )}
          </div>
        )}
        metadata={[
          { label: 'Año vigente', value: categoria.anio_vigente ?? '—' },
          { label: 'Edad', value: formatRangoEdad(categoria) },
          { label: 'Género', value: getGeneroLabel(categoria.genero) },
          { label: 'Tipo', value: getTipoLabel(categoria.tipo) },
        ]}
      />

      <PersonTabs key={id} tabs={tabs} />

      <AssignDocenteModal
        key={`assign-${modalKey}`}
        opened={isAssignOpen}
        onClose={() => setIsAssignOpen(false)}
        onSubmit={handleAssignDocente}
        categoria={categoria}
        docentes={docentes}
        cargos={cargos}
        categorias={categorias}
        assignedDocenteIds={docenteCategorias.map((docenteCategoria) => docenteCategoria.docente?.docente_id)}
      />

      <ConfirmRemoveDocenteModal
        key={`remove-${modalKey}`}
        opened={removal.opened}
        onClose={() => setRemoval((current) => ({ ...current, opened: false }))}
        onConfirm={handleRemoveDocente}
        docenteCategoria={removal.docenteCategoria}
        categoria={categoria}
      />
    </div>
  )
}

export default CategoriaDetail
