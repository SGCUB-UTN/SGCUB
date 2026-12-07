import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { EMAIL_PATH } from '../components/comunicaciones/emailRoutes'
import { mailContactOf, mailContactsMap } from '../components/comunicaciones/mailContacts'
import { getCategorias } from '../api/categorias'
import { getComunicacionesKPIs, getContactosMail, postEnviarNotificacion } from '../api/comunicaciones'
import { getJugadores } from '../api/jugadores'
import { getSocios } from '../api/socios'
import ConfirmSendModal from '../components/comunicaciones/ConfirmSendModal'
import CoverageAlerts from '../components/comunicaciones/CoverageAlerts'
import ExcludedListModal from '../components/comunicaciones/ExcludedListModal'
import IndividualPlayerSelector from '../components/comunicaciones/IndividualPlayerSelector'
import MessageComposer from '../components/comunicaciones/MessageComposer'
import { unknownVariablesError } from '../components/comunicaciones/mailVariables'
import PreviewModal from '../components/comunicaciones/PreviewModal'
import ScopeSelector from '../components/comunicaciones/ScopeSelector'
import SegmentedCategoriesSelector from '../components/comunicaciones/SegmentedCategoriesSelector'
import { SecondaryButton } from '../components/personas/tabs/parts'
import PageHeader from '../components/shared/PageHeader'
import { PANEL_BODY_CLASS, PANEL_CLASS } from '../components/shared/panel'
import SectionHeading from '../components/shared/SectionHeading'
import { HeadingSkeleton, LineSkeletons, SkeletonStatus } from '../components/shared/Skeleton'

function NuevoEnvioSkeleton() {
  return (
    <SkeletonStatus label="Cargando formulario de nuevo envío..." className="flex flex-col gap-5">
      <div className={PANEL_CLASS}>
        <HeadingSkeleton />
        <div className={PANEL_BODY_CLASS}>
          <LineSkeletons count={4} className="flex flex-col gap-4" />
        </div>
      </div>
      <div className={PANEL_CLASS}>
        <HeadingSkeleton />
        <div className={PANEL_BODY_CLASS}>
          <LineSkeletons count={3} className="flex flex-col gap-4" />
        </div>
      </div>
    </SkeletonStatus>
  )
}

export default function Comunicaciones() {
  const navigate = useNavigate()

  const [isLoading, setIsLoading] = useState(true)
  const [remitente, setRemitente] = useState(null)
  const [categorias, setCategorias] = useState([])
  const [socios, setSocios] = useState([])
  const [mailContacts, setMailContacts] = useState(null)
  const [jugadores, setJugadores] = useState([])

  const [scope, setScope] = useState('segmentada')
  const [selectedCategoryIds, setSelectedCategoryIds] = useState([])
  const [selectedSocio, setSelectedSocio] = useState(null)

  const [asunto, setAsunto] = useState('')
  const [cuerpo, setCuerpo] = useState('')
  const [validationError, setValidationError] = useState('')

  const [isPreviewOpen, setIsPreviewOpen] = useState(false)
  const [isConfirmOpen, setIsConfirmOpen] = useState(false)
  const [isExcludedOpen, setIsExcludedOpen] = useState(false)
  const [isSending, setIsSending] = useState(false)

  useEffect(() => {
    const fetchAllData = async () => {
      setIsLoading(true)
      try {
        const [kpisRes, catRes, socRes, jugRes, contactsRes] = await Promise.allSettled([
          getComunicacionesKPIs(),
          getCategorias(),
          getSocios(),
          getJugadores(),
          getContactosMail(),
        ])

        if (kpisRes.status === 'fulfilled' && kpisRes.value?.remitente) {
          setRemitente(kpisRes.value.remitente)
        }
        if (catRes.status === 'fulfilled' && Array.isArray(catRes.value)) {
          setCategorias(catRes.value)
        }
        if (socRes.status === 'fulfilled' && Array.isArray(socRes.value)) {
          setSocios(socRes.value)
        }
        if (jugRes.status === 'fulfilled' && Array.isArray(jugRes.value)) {
          setJugadores(jugRes.value)
        }
        if (contactsRes.status === 'fulfilled' && Array.isArray(contactsRes.value)) {
          setMailContacts(mailContactsMap(contactsRes.value))
        }
      } finally {
        setIsLoading(false)
      }
    }
    fetchAllData()
  }, [])

  const activeSocios = useMemo(() => {
    return socios.filter(
      (s) => !s.estado_administrativo_nombre || s.estado_administrativo_nombre === 'Activo'
    )
  }, [socios])

  // Mapa de categoria_id -> array de socios activos pertenecientes a esa categoría
  const { categorySociosMap, categoryCounts } = useMemo(() => {
    const map = {}
    const counts = {}
    const socioById = new Map(activeSocios.map((s) => [String(s.socio_id || s.id), s]))

    jugadores.forEach((jug) => {
      const isJugadorActivo = !jug.estado?.nombre || jug.estado.nombre === 'Activo'
      if (!isJugadorActivo) return

      const rawSocio = jug.socio
      if (!rawSocio) return
      const socioId = String(rawSocio.socio_id || rawSocio.id || rawSocio)
      const socioObj =
        socioById.get(socioId) ||
        (typeof rawSocio === 'object' ? rawSocio : null)
      if (!socioObj) return

      const catIds = [
        jug.categoria?.categoria_id ?? jug.categoria,
        jug.categoria_secundaria?.categoria_id ?? jug.categoria_secundaria,
      ].filter(Boolean)

      catIds.forEach((catId) => {
        if (!map[catId]) {
          map[catId] = new Map()
        }
        map[catId].set(socioId, socioObj)
      })
    })

    Object.keys(map).forEach((catId) => {
      counts[catId] = map[catId].size
    })

    return { categorySociosMap: map, categoryCounts: counts }
  }, [jugadores, activeSocios])

  // Destinatarios objetivo según el alcance seleccionado
  const targetSocios = useMemo(() => {
    if (scope === 'individual') {
      return selectedSocio ? [selectedSocio] : []
    }
    if (scope === 'padron') {
      return activeSocios
    }
    if (scope === 'segmentada') {
      const uniqueMap = new Map()
      selectedCategoryIds.forEach((catId) => {
        const catMap = categorySociosMap[catId]
        if (catMap) {
          catMap.forEach((socioObj, socioId) => {
            uniqueMap.set(socioId, socioObj)
          })
        }
      })
      return Array.from(uniqueMap.values())
    }
    return []
  }, [scope, selectedSocio, activeSocios, selectedCategoryIds, categorySociosMap])

  const coverage = useMemo(() => {
    const reachable = []
    const excluded = []
    targetSocios.forEach((s) => {
      if (mailContactOf(s, mailContacts)) reachable.push(s)
      else excluded.push(s)
    })
    return {
      totalCount: targetSocios.length,
      validCount: reachable.length,
      excludedCount: excluded.length,
      reachableSocios: reachable,
      excludedSocios: excluded,
    }
  }, [targetSocios, mailContacts])

  const previewSample = useMemo(() => {
    const first = coverage.reachableSocios[0]
    if (!first) return null
    return { socioId: first.socio_id || first.id, name: `${first.nombre || ''} ${first.apellido || ''}`.trim() }
  }, [coverage])

  const handleToggleCategory = (catId) => {
    setValidationError('')
    setSelectedCategoryIds((prev) =>
      prev.includes(catId) ? prev.filter((id) => id !== catId) : [...prev, catId]
    )
  }

  const handleSelectAllCategories = (ids) => {
    setValidationError('')
    setSelectedCategoryIds((prev) => Array.from(new Set([...prev, ...ids])))
  }

  const handleClearCategories = (ids) => {
    setValidationError('')
    setSelectedCategoryIds((prev) => prev.filter((id) => !ids.includes(id)))
  }

  const getScopeText = () => {
    if (scope === 'individual') {
      return selectedSocio
        ? `${selectedSocio.nombre} ${selectedSocio.apellido}`
        : 'Socio individual'
    }
    if (scope === 'padron') {
      return `Todo el padrón activo (${activeSocios.length} socios)`
    }
    return `${selectedCategoryIds.length} ${
      selectedCategoryIds.length === 1 ? 'categoría deportiva' : 'categorías deportivas'
    }`
  }

  const validateBeforeAction = () => {
    if (scope === 'individual' && !selectedSocio) {
      setValidationError('Seleccioná un socio destinatario para el envío individual.')
      return false
    }
    if (scope === 'segmentada' && selectedCategoryIds.length === 0) {
      setValidationError('Seleccioná al menos una categoría deportiva para el envío.')
      return false
    }
    if (coverage.validCount === 0) {
      setValidationError(
        'Ninguno de los destinatarios seleccionados tiene un email cargado.'
      )
      return false
    }
    if (!asunto.trim()) {
      setValidationError('Ingresá un asunto para el comunicado antes de continuar.')
      return false
    }
    if (!cuerpo.trim()) {
      setValidationError('Escribí el cuerpo del mensaje antes de continuar.')
      return false
    }
    const variablesError = unknownVariablesError(asunto, cuerpo)
    if (variablesError) {
      setValidationError(variablesError)
      return false
    }
    setValidationError('')
    return true
  }

  const handleOpenPreview = () => {
    setValidationError('')
    setIsPreviewOpen(true)
  }

  const handleOpenConfirm = () => {
    if (validateBeforeAction()) {
      setIsConfirmOpen(true)
    }
  }

  const handleConfirmSend = async () => {
    setIsSending(true)
    setValidationError('')
    try {
      const enviosList = coverage.reachableSocios
        .map((s) => s.socio_id || s.id)
        .filter(Boolean)
        .map((socioId) => ({ socio: socioId, canal: 'MAIL', estado: 'PROGRAMADA' }))

      const created = await postEnviarNotificacion({
        titulo: asunto.trim(),
        asunto: asunto.trim(),
        contenido: cuerpo.trim(),
        envios: enviosList,
      })

      setIsConfirmOpen(false)
      navigate(EMAIL_PATH, { state: { flashResult: created } })
    } catch (err) {
      const detail =
        err?.response?.data?.detail ||
        err?.message ||
        'Ocurrió un error al procesar el envío de la notificación.'
      setValidationError(String(detail))
      setIsConfirmOpen(false)
    } finally {
      setIsSending(false)
    }
  }

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        breadcrumb={[
          { label: 'Comunicaciones' },
          { label: 'Email', to: EMAIL_PATH },
          { label: 'Nuevo envío' },
        ]}
        title="Nuevo envío"
        subtitle="Elegí los destinatarios y redactá el comunicado que reciben por email."
        actions={
          <SecondaryButton
            type="button"
            icon="arrow_back"
            onClick={() => navigate(EMAIL_PATH)}
          >
            Volver a Email
          </SecondaryButton>
        }
      />

      {isLoading ? (
        <NuevoEnvioSkeleton />
      ) : (
        <>
          <section className={PANEL_CLASS} aria-labelledby="destinatarios-heading">
            <SectionHeading
              id="destinatarios-heading"
              icon="group"
              title="1. Destinatarios"
            />
            <div className={`${PANEL_BODY_CLASS} flex flex-col gap-5`}>
              <ScopeSelector
                scope={scope}
                setScope={(newScope) => {
                  setValidationError('')
                  setScope(newScope)
                }}
              />

              {scope === 'individual' && (
                <IndividualPlayerSelector
                  socios={activeSocios}
                  selectedSocio={selectedSocio}
                  onSelectSocio={(socio) => {
                    setValidationError('')
                    setSelectedSocio(socio)
                  }}
                  mailContacts={mailContacts}
                />
              )}

              {scope === 'segmentada' && (
                <SegmentedCategoriesSelector
                  categorias={categorias}
                  categoryCounts={categoryCounts}
                  selectedCategoryIds={selectedCategoryIds}
                  onToggleCategory={handleToggleCategory}
                  onSelectAll={handleSelectAllCategories}
                  onClearAll={handleClearCategories}
                />
              )}

              <CoverageAlerts
                validCount={coverage.validCount}
                totalCount={coverage.totalCount}
                excludedCount={coverage.excludedCount}
                onOpenExcluded={
                  coverage.excludedCount > 0 ? () => setIsExcludedOpen(true) : undefined
                }
              />
            </div>
          </section>

          <section className={PANEL_CLASS} aria-labelledby="mensaje-heading">
            <SectionHeading
              id="mensaje-heading"
              icon="mail"
              title="2. Redacción del comunicado"
            />
            <div className={PANEL_BODY_CLASS}>
              <MessageComposer
                asunto={asunto}
                setAsunto={(val) => {
                  if (validationError) setValidationError('')
                  setAsunto(val)
                }}
                cuerpo={cuerpo}
                setCuerpo={(val) => {
                  if (validationError) setValidationError('')
                  setCuerpo(val)
                }}
                remitente={remitente}
                validationError={validationError}
                onOpenPreview={handleOpenPreview}
                onOpenConfirm={handleOpenConfirm}
              />
            </div>
          </section>
        </>
      )}

      <PreviewModal
        isOpen={isPreviewOpen}
        onClose={() => setIsPreviewOpen(false)}
        asunto={asunto}
        cuerpo={cuerpo}
        sample={previewSample}
      />

      <ConfirmSendModal
        isOpen={isConfirmOpen}
        onClose={() => setIsConfirmOpen(false)}
        onConfirm={handleConfirmSend}
        isSending={isSending}
        asunto={asunto}
        validCount={coverage.validCount}
        scopeText={getScopeText()}
        remitente={remitente}
      />

      <ExcludedListModal
        isOpen={isExcludedOpen}
        onClose={() => setIsExcludedOpen(false)}
        excludedList={coverage.excludedSocios}
        title="Socios sin email"
        description="No reciben este comunicado. Cargá el email en la ficha de cada socio."
      />
    </div>
  )
}
