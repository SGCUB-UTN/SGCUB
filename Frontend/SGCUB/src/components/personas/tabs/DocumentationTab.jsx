import { useState } from 'react'
import useToast from '../../../hooks/useToast'
import { PrimaryButton, SecondaryButton, SegmentedTabs, TAB_PANEL_CLASS, TableFooter, TabHeader } from './parts'
import useDocumentUploadForm from '../../../hooks/useDocumentUploadForm'
import DocumentacionUploadModal from '../../documental/DocumentacionUploadModal'
import DocumentacionDeleteModal from '../../documental/DocumentacionDeleteModal'
import DocumentTemplateModal from '../../documental/DocumentTemplateModal'
import GenerateDocumentMenu from '../../documental/GenerateDocumentMenu'
import PersonaDocumentsTable from '../../documental/PersonaDocumentsTable'
import MissingDocumentsTable from '../../documental/MissingDocumentsTable'
import { appliesToProfile, findMissingDocumentTypes } from '../../documental/missingDocuments'
import { SectionEmpty } from '../../shared/FlushSection'
import { INSET_PADDING_X_CLASS } from '../../shared/flushTable'
import { KpiColumn, KpiGrid } from '../../shared/Kpi'
import { ListSkeleton } from '../../shared/Skeleton'

const ACTIVE = 'vigentes'
const HISTORY = 'historial'
const PANEL_ID = 'documentation-section-panel'

const countByStatus = (documents, status) => documents.filter((doc) => doc.status === status).length

export default function DocumentationTab({ documentation, personaId, personaType, personaInfo, readOnly = false }) {
  const { showToast } = useToast()
  const {
    tipos,
    isLoading: loading,
    subirDocumento,
    actualizarDocumento,
    borrarDocumento,
    getNombreTipo,
    documentosActivos,
    documentosHistoricos
  } = documentation
  const upload = useDocumentUploadForm({ tipos, create: subirDocumento, update: actualizarDocumento })

  const [deleteModalOpen, setDeleteModalOpen] = useState(false)
  const [docToDelete, setDocToDelete] = useState(null)
  const [deleting, setDeleting] = useState(false)
  const [activeSection, setActiveSection] = useState(ACTIVE)
  const [templateTipo, setTemplateTipo] = useState(null)

  // Enabled types that apply to this profile; when editing, the document's own type is always offered
  const tiposFiltrados = tipos.filter(t => (
    String(t.id_tipo_documento) === String(upload.form.tipo_documento)
    || (t.activo && appliesToProfile(t, personaType))
  ))
  const missingTipos = findMissingDocumentTypes(tipos, documentosActivos, personaType)
  const findTipo = (tipoId) => tipos.find((tipo) => String(tipo.id_tipo_documento) === String(tipoId))
  const isGenerable = (tipo) => Boolean(tipo?.tiene_plantilla && tipo.activo && appliesToProfile(tipo, personaType))
  const generableTipos = tipos.filter(isGenerable)
  const canGenerate = (doc) => isGenerable(findTipo(doc.tipo_documento))

  const handleDeleteClick = (doc) => {
    setDocToDelete(doc)
    setDeleteModalOpen(true)
  }

  const handleNewClick = (tipo = null) => upload.openNew(personaId, tipo ? tipo.id_tipo_documento : '')

  const handleUploadSigned = (tipo) => {
    setTemplateTipo(null)
    handleNewClick(tipo)
  }

  const confirmDelete = async () => {
    if (!docToDelete) return
    setDeleting(true)
    try {
      await borrarDocumento(docToDelete.id_documento)
      setDeleteModalOpen(false)
      setDocToDelete(null)
      showToast({ title: 'Documento eliminado' })
    } catch (error) {
      console.error('Error deleting document:', error)
      showToast({ tone: 'error', title: 'No se pudo eliminar el documento', description: 'Probá de nuevo en unos minutos.' })
    } finally {
      setDeleting(false)
    }
  }

  const handleDownloadZip = async (scope) => {
    try {
      const { downloadZip } = await import('../../../api/documentacion');
      const blob = await downloadZip(personaId, scope);
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.style.display = 'none';
      a.href = url;
      a.download = personaInfo?.dni ? `${personaInfo.dni}-${personaInfo.nombre}_${personaInfo.apellido}_${scope}.zip`.replace(/\s+/g, '_') : `documentos_${personaId}_${scope}.zip`;
      document.body.appendChild(a);
      a.click();
      window.URL.revokeObjectURL(url);
    } catch (err) {
      console.error("Error descargando ZIP:", err);
      showToast({
        tone: 'error',
        title: 'No se pudo descargar el ZIP',
        description: err.response?.data?.detail || 'Probá de nuevo en unos minutos.',
      })
    }
  }

  if (loading) return <ListSkeleton label="Cargando documentación..." rows={4} />

  const sections = [
    { value: ACTIVE, id: 'documentos-vigentes-title', icon: 'description', title: 'Vigentes', count: documentosActivos.length },
    { value: HISTORY, id: 'documentos-historial-title', icon: 'history', title: 'Historial', count: documentosHistoricos.length },
  ]
  const expiringCount = countByStatus(documentosActivos, 'por_vencer')
  const expiredCount = countByStatus(documentosActivos, 'vencido')

  return (
    <div className="flex flex-col">
      <TabHeader
        title="Documentación"
      />

      <KpiGrid columns={4} className={`py-5 border-b border-surface-container ${INSET_PADDING_X_CLASS}`}>
        <KpiColumn label="Vigentes" value={countByStatus(documentosActivos, 'vigente')} />
        <KpiColumn label="Por vencer" value={expiringCount} tone={expiringCount ? 'text-amber-700' : 'text-on-surface'} />
        <KpiColumn label="Vencidos" value={expiredCount} tone={expiredCount ? 'text-error' : 'text-on-surface'} />
        <KpiColumn label="Faltantes" value={missingTipos.length} tone={missingTipos.length ? 'text-error' : 'text-on-surface'} />
      </KpiGrid>

      {missingTipos.length > 0 && (
        <MissingDocumentsTable
          tipos={missingTipos}
          onUpload={readOnly ? undefined : handleNewClick}
          onGenerate={readOnly ? undefined : setTemplateTipo}
          className="mt-6"
        />
      )}

      <SegmentedTabs
        label="Documentación de la persona"
        sections={sections}
        value={activeSection}
        onChange={setActiveSection}
        panelId={PANEL_ID}
        className="mt-6"
      />

      <div className={TAB_PANEL_CLASS}>
        <div id={PANEL_ID} role="tabpanel" aria-labelledby={sections.find((section) => section.value === activeSection).id}>
          {activeSection === ACTIVE && (
            <>
              {documentosActivos.length === 0 ? (
                <SectionEmpty>Todavía no hay documentación cargada para esta persona.</SectionEmpty>
              ) : (
                <PersonaDocumentsTable
                  documents={documentosActivos}
                  getTypeName={getNombreTipo}
                  onEdit={readOnly ? undefined : upload.openEdit}
                  onDelete={readOnly ? undefined : handleDeleteClick}
                  canGenerate={canGenerate}
                  onGenerate={readOnly ? undefined : (doc) => setTemplateTipo(findTipo(doc.tipo_documento))}
                />
              )}
              <TableFooter>
                {(() => {
                  const noActiveZip = !documentosActivos.some((doc) => doc.archivoUrl) && !personaInfo?.foto_url
                  const title = noActiveZip ? 'No hay documentos ni foto carnet cargados para descargar' : 'Descargar documentación vigente en ZIP'
                  return (
                    <span className="inline-flex" title={title}>
                      <SecondaryButton
                        icon="folder_zip"
                        onClick={() => handleDownloadZip(ACTIVE)}
                        disabled={noActiveZip}
                      >
                        Descargar ZIP
                      </SecondaryButton>
                    </span>
                  )
                })()}
                {!readOnly && (
                  <>
                    <GenerateDocumentMenu tipos={generableTipos} onSelect={setTemplateTipo} />
                    <PrimaryButton icon="upload_file" onClick={() => handleNewClick()}>Cargar documento</PrimaryButton>
                  </>
                )}
              </TableFooter>
            </>
          )}
          {activeSection === HISTORY && (
            <>
              {documentosHistoricos.length === 0 ? (
                <SectionEmpty>No hay versiones anteriores de los documentos.</SectionEmpty>
              ) : (
                <PersonaDocumentsTable
                  documents={documentosHistoricos}
                  getTypeName={getNombreTipo}
                  onDelete={readOnly ? undefined : handleDeleteClick}
                  isHistory
                />
              )}
              <TableFooter>
                {(() => {
                  const noHistoryZip = !documentosHistoricos.some((doc) => doc.archivoUrl)
                  const title = noHistoryZip ? 'No hay documentos históricos con archivos adjuntos' : 'Descargar historial de documentación en ZIP'
                  return (
                    <span className="inline-flex" title={title}>
                      <SecondaryButton
                        icon="folder_zip"
                        onClick={() => handleDownloadZip(HISTORY)}
                        disabled={noHistoryZip}
                      >
                        Descargar ZIP
                      </SecondaryButton>
                    </span>
                  )
                })()}
              </TableFooter>
            </>
          )}
        </div>
      </div>

      <DocumentacionUploadModal 
        isOpen={upload.isOpen} 
        onClose={upload.close} 
        onSubmit={upload.handleSubmit} 
        form={upload.form} 
        onChange={upload.handleChange} 
        tipos={tiposFiltrados} 
        isEditing={upload.isEditing}
        error={upload.error}
        saving={upload.saving}
      />

      <DocumentTemplateModal
        tipo={templateTipo}
        personaId={personaId}
        onClose={() => setTemplateTipo(null)}
        onUpload={handleUploadSigned}
      />

      <DocumentacionDeleteModal 
        isOpen={deleteModalOpen} 
        onClose={() => setDeleteModalOpen(false)}
        onConfirm={confirmDelete}
        document={docToDelete}
        typeName={docToDelete ? getNombreTipo(docToDelete.tipo_documento) : ''}
        deleting={deleting}
      />
    </div>
  )
}
