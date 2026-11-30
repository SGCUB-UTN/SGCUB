import { useEffect, useState } from 'react'
import { descargarComprobantePdf, getComprobantesByCuota } from '../../api/comprobantes'
import { formatAmount, formatDate } from '../personas/format'
import { PrimaryButton, SecondaryButton } from '../personas/tabs/parts'
import ComprobanteDetailModal from './ComprobanteDetailModal'
import RemoveCuotaItemModal, { RemoveItemButton } from './CuotaItemRemoval'
import { SUMMARY_GROUP_CLASS } from './formParts'
import { isPaid } from './accountStatement'
import { isAdjustment, isLateFee, isRegistration, itemLabel, itemTone, removalBlocker } from './cuotaItems'
import { ListSkeleton } from '../shared/Skeleton'
import { WhatsAppIcon } from './WhatsAppComprobanteButton'
import useToast from '../../hooks/useToast'
import { sendReceiptToWhatsApp } from '../../utils/whatsapp'
import { socioRecipients } from '../../utils/whatsappRecipients'
import WhatsAppRecipientMenu from '../shared/WhatsAppRecipientMenu'

const CARD_CLASS = 'rounded-lg border border-outline-variant/30 bg-surface-container-lowest shadow-sm'

const LAYOUTS = {
  cards: {
    wrapper: 'flex flex-col gap-4',
    grid: 'grid grid-cols-1 lg:grid-cols-3 gap-4',
    main: 'lg:col-span-2 min-w-0',
    side: 'min-w-0',
    concepts: `${CARD_CLASS} p-4`,
    receipts: `${CARD_CLASS} p-4`,
    summary: `${CARD_CLASS} p-4 h-full`,
  },
  flat: {
    wrapper: 'flex flex-col divide-y divide-outline-variant/30',
    grid: 'grid grid-cols-1 lg:grid-cols-3 divide-y lg:divide-y-0 lg:divide-x divide-outline-variant/30 pb-4',
    main: 'lg:col-span-2 min-w-0 pb-4 lg:pb-0 lg:pr-6',
    side: 'min-w-0 pt-4 lg:pt-0 lg:pl-6',
    concepts: '',
    receipts: 'pt-4',
    summary: '',
  },
}

const CARD_TITLE_CLASS = `${SUMMARY_GROUP_CLASS} mb-0`

const ICON_BUTTON_CLASS = 'w-9 h-9 shrink-0 inline-flex items-center justify-center rounded-lg border border-outline-variant/40 text-on-surface-variant hover:bg-surface-container hover:text-primary transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed'
const WHATSAPP_ICON_BUTTON_CLASS = 'w-9 h-9 shrink-0 inline-flex items-center justify-center rounded-lg border border-emerald-500/40 text-emerald-600 hover:bg-emerald-500/10 hover:text-emerald-700 transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500/60'
const WHATSAPP_DISABLED_BUTTON_CLASS = 'w-9 h-9 shrink-0 inline-flex items-center justify-center rounded-lg border border-outline-variant/30 text-on-surface-variant/30 cursor-not-allowed'

const isAnnulled = (comprobante) => comprobante.estado === 'Anulado'

const PAID_HINT = 'La cuota ya está paga'

const sumItems = (items) => items.reduce((total, item) => total + Number(item.monto ?? 0) * (item.es_descuento ? -1 : 1), 0)

function ReceiptRow({ comprobante, onOpen, fallbackSocio }) {
  const { showToast } = useToast()
  const [downloading, setDownloading] = useState(false)
  const [sharingWhatsApp, setSharingWhatsApp] = useState(false)
  const [error, setError] = useState('')
  const annulled = isAnnulled(comprobante)
  const targetSocio = comprobante.socio || fallbackSocio
  const recipients = socioRecipients(targetSocio)

  const download = async () => {
    setDownloading(true)
    setError('')
    try {
      await descargarComprobantePdf(comprobante.comprobante_id)
    } catch {
      setError('No se pudo descargar el comprobante.')
    } finally {
      setDownloading(false)
    }
  }

  const handleSendWhatsApp = async (recipient) => {
    if (sharingWhatsApp) return
    setSharingWhatsApp(true)
    try {
      await sendReceiptToWhatsApp({
        socio: targetSocio,
        phone: recipient.phone,
        comprobanteId: comprobante.comprobante_id,
        comprobanteCodigo: comprobante.codigo || `COM-${String(comprobante.numero).padStart(8, '0')}`,
        montoTotal: comprobante.monto_total,
        tipo: annulled ? 'anulado' : 'comprobante',
        onToast: showToast,
      })
    } finally {
      setSharingWhatsApp(false)
    }
  }

  return (
    <li className="py-1 first:pt-0 last:pb-0">
      <div
        role="button"
        tabIndex={0}
        onClick={() => onOpen(comprobante)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault()
            onOpen(comprobante)
          }
        }}
        title={`Ver comprobante ${comprobante.codigo || `#${comprobante.numero}`}`}
        className="flex items-center gap-3 p-2 rounded-lg cursor-pointer transition-colors hover:bg-surface-container/70 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60"
      >
        <span className={`material-symbols-outlined text-[22px] shrink-0 ${annulled ? 'text-outline' : 'text-primary'}`} aria-hidden="true">receipt_long</span>
        <div className="flex flex-col min-w-0 flex-1">
          <div className="flex items-center gap-2 flex-wrap">
            <span className={`text-base font-semibold ${annulled ? 'text-on-surface-variant line-through' : 'text-on-surface'}`}>Comprobante {comprobante.codigo || `#${comprobante.numero}`}</span>
            {annulled && (
              <span className="px-2 py-0.5 rounded text-xs font-bold border bg-error-container text-on-error-container border-error/20">
                {comprobante.estado}
              </span>
            )}
          </div>
          <span className="text-sm text-on-surface-variant">
            {formatDate(comprobante.fecha_emision)} · <span className="font-semibold text-on-surface">{formatAmount(comprobante.monto_total)}</span>
          </span>
        </div>
        <div className="flex items-center gap-1.5 shrink-0" onClick={(e) => e.stopPropagation()}>
          <WhatsAppRecipientMenu recipients={recipients} onSend={handleSendWhatsApp}>
            {({ recipient, disabledReason, onClick, chooses }) => (
              <button
                type="button"
                onClick={onClick}
                disabled={Boolean(disabledReason) || sharingWhatsApp}
                title={disabledReason || (chooses ? 'Elegir a qué familiar enviárselo' : `Enviar por WhatsApp a ${recipient.name} (${recipient.phone})`)}
                aria-label={`Enviar comprobante ${comprobante.codigo || comprobante.numero} por WhatsApp`}
                className={disabledReason ? WHATSAPP_DISABLED_BUTTON_CLASS : WHATSAPP_ICON_BUTTON_CLASS}
              >
                {sharingWhatsApp ? (
                  <span className="material-symbols-outlined text-[18px] animate-spin" aria-hidden="true">
                    progress_activity
                  </span>
                ) : (
                  <WhatsAppIcon className="w-4 h-4 shrink-0" />
                )}
              </button>
            )}
          </WhatsAppRecipientMenu>
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation()
              download()
            }}
            disabled={downloading}
            title="Descargar PDF"
            aria-label={`Descargar comprobante ${comprobante.codigo || comprobante.numero}`}
            className={ICON_BUTTON_CLASS}
          >
            <span className={`material-symbols-outlined text-[20px] ${downloading ? 'animate-spin' : ''}`} aria-hidden="true">
              {downloading ? 'progress_activity' : 'download'}
            </span>
          </button>
        </div>
      </div>
      {error && <p className="text-sm text-error pl-4 mt-1" role="alert">{error}</p>}
    </li>
  )
}

function ConceptLine({ label, detail, value, className = 'text-on-surface', action = null }) {
  return (
    <div className={`flex items-center justify-between gap-3 py-2 border-b border-outline-variant/20 ${className}`}>
      <div className="flex flex-col min-w-0">
        <span>{label}</span>
        {detail && <span className="text-sm text-on-surface-variant truncate" title={detail}>{detail}</span>}
      </div>
      <div className="flex items-center gap-1.5 shrink-0">
        <span className="tabular-nums whitespace-nowrap">{value}</span>
        <span className="w-6 shrink-0">{action}</span>
      </div>
    </div>
  )
}

const lateFeeDueDate = (cuota, item) => {
  const step = Number(item.vencimiento)
  if (step === 1 || step === 2) return formatDate(cuota[`fecha_venc${step}`])
  return `${formatDate(cuota.fecha_venc1)} · ${formatDate(cuota.fecha_venc2)}`
}

function ConceptsCard({ cuota, onRemove, className }) {
  const items = cuota.items ?? []
  const charges = items.filter((item) => !isAdjustment(item))
  const adjustments = items.filter(isAdjustment)

  return (
    <div className={`${className} flex flex-col gap-3 h-full`} role="region" aria-label="Detalle de conceptos">
      <h4 className={CARD_TITLE_CLASS}>Detalle de conceptos</h4>
      <div className="flex flex-col text-base">
        {charges.map((item) => {
          const blocker = onRemove && isRegistration(item) ? removalBlocker(cuota, item) : null
          return (
            <ConceptLine
              key={item.item_cuota_id}
              label={itemLabel(item)}
              value={formatAmount(Number(item.monto ?? 0))}
              action={blocker === null ? null : (
                <RemoveItemButton
                  label={`Eliminar ${itemLabel(item)}`}
                  blocker={blocker}
                  onClick={() => onRemove(item)}
                />
              )}
            />
          )
        })}
        {adjustments.length > 0 && (
          <>
            <ConceptLine label="Subtotal" value={formatAmount(sumItems(charges))} className="font-semibold text-on-surface" />
            {adjustments.map((item) => {
              const tone = itemTone(item)
              const blocker = onRemove ? removalBlocker(cuota, item) : null
              return (
                <ConceptLine
                  key={item.item_cuota_id}
                  label={itemLabel(item)}
                  detail={item.es_descuento ? item.motivo : isLateFee(item) ? lateFeeDueDate(cuota, item) : ''}
                  value={`${tone.sign}${formatAmount(Number(item.monto ?? 0))}`}
                  className={tone.className}
                  action={blocker === null ? null : (
                    <RemoveItemButton
                      label={`Eliminar ${itemLabel(item)}`}
                      blocker={blocker}
                      onClick={() => onRemove(item)}
                    />
                  )}
                />
              )
            })}
          </>
        )}
      </div>
      <div className="mt-auto flex items-baseline justify-between gap-3 pt-1 text-base font-bold text-on-surface">
        <span className="uppercase tracking-wider text-sm">Total calculado</span>
        <span className="tabular-nums whitespace-nowrap pr-[30px]">{formatAmount(Number(cuota.monto_total ?? 0))}</span>
      </div>
    </div>
  )
}

function SummaryRow({ label, value, className = 'text-on-surface' }) {
  return (
    <div className={`flex items-baseline justify-between gap-3 ${className}`}>
      <span>{label}</span>
      <span className="tabular-nums whitespace-nowrap">{value}</span>
    </div>
  )
}

function PaymentSummaryCard({ cuota, onPay, onAssignBenefit, onAssignScholarship, extraActions, className }) {
  const paid = isPaid(cuota)
  const pending = Number(cuota.saldo_pendiente ?? 0)
  const payable = !paid && pending > 0
  return (
    <div className={`${className} flex flex-col gap-3`} role="region" aria-label="Resumen de pago">
      <h4 className={CARD_TITLE_CLASS}>Resumen de pago</h4>
      <div className="flex flex-col gap-1.5 text-base">
        <SummaryRow label="Total cuota" value={formatAmount(Number(cuota.monto_total ?? 0))} />
        <SummaryRow label="Pagado" value={formatAmount(Number(cuota.monto_pagado ?? 0))} />
        <div className="pt-2 mt-0.5 border-t border-outline-variant/30">
          {payable ? (
            <SummaryRow label="Pendiente" value={formatAmount(pending)} className="font-bold text-error" />
          ) : (
            <p className="flex items-center gap-1.5 font-semibold text-emerald-700">
              <span className="material-symbols-outlined text-[20px]" aria-hidden="true">task_alt</span>
              Cuota pagada
            </p>
          )}
        </div>
      </div>
      {(onPay || onAssignBenefit || onAssignScholarship || extraActions) && (
        <div className="flex flex-col gap-2 [&>button]:justify-center">
          {onPay && payable && (
            <PrimaryButton icon="payments" onClick={() => onPay(cuota)}>
              {`Pagar · ${formatAmount(pending)}`}
            </PrimaryButton>
          )}
          {onAssignBenefit && (
            <SecondaryButton icon="sell" onClick={() => onAssignBenefit(cuota)} disabled={paid} title={paid ? PAID_HINT : undefined}>
              Agregar descuento
            </SecondaryButton>
          )}
          {onAssignScholarship && (
            <SecondaryButton icon="school" onClick={() => onAssignScholarship(cuota)}>
              Asignar beca
            </SecondaryButton>
          )}
          {extraActions}
        </div>
      )}
    </div>
  )
}

function ReceiptsCard({ cuotaId, onOpen, className, fallbackSocio }) {
  const [receipts, setReceipts] = useState({ loading: true, error: '', items: [] })

  useEffect(() => {
    let active = true
    getComprobantesByCuota(cuotaId)
      .then((items) => active && setReceipts({ loading: false, error: '', items: items ?? [] }))
      .catch(() => active && setReceipts({ loading: false, error: 'No se pudieron cargar los comprobantes.', items: [] }))
    return () => { active = false }
  }, [cuotaId])

  return (
    <div className={`${className} flex flex-col gap-2 min-w-0`} role="region" aria-label="Comprobantes asociados">
      <h4 className={CARD_TITLE_CLASS}>Comprobantes asociados</h4>
      {receipts.loading && <ListSkeleton label="Cargando comprobantes..." rows={2} />}
      {receipts.error && <p className="text-sm text-error" role="alert">{receipts.error}</p>}
      {!receipts.loading && !receipts.error && (receipts.items.length ? (
        <ul className="flex flex-col divide-y divide-outline-variant/20">
          {receipts.items.map((comprobante) => (
            <ReceiptRow
              key={comprobante.comprobante_id}
              comprobante={comprobante}
              onOpen={onOpen}
              fallbackSocio={fallbackSocio}
            />
          ))}
        </ul>
      ) : (
        <p className="flex items-center gap-2 text-base text-on-surface-variant">
          <span className="material-symbols-outlined text-[20px] text-outline" aria-hidden="true">receipt</span>
          Sin comprobantes
        </p>
      ))}
    </div>
  )
}

function CuotaDetailPanel({ cuota, colSpan, onPay, onAssignBenefit, onAssignScholarship, onChanged, extraActions, flat = false, readOnly = false }) {
  const layout = flat ? LAYOUTS.flat : LAYOUTS.cards
  const [selectedId, setSelectedId] = useState(null)
  const [removingItem, setRemovingItem] = useState(null)

  return (
    <tr className="bg-surface-container-low/60">
      <td colSpan={colSpan} className="px-4 py-4 border-l-4 border-primary">
        <div className={layout.wrapper}>
          <div className={layout.grid}>
            <div className={layout.main}>
              <ConceptsCard cuota={cuota} onRemove={onChanged && !readOnly ? setRemovingItem : undefined} className={layout.concepts} />
            </div>
            <div className={layout.side}>
              <PaymentSummaryCard cuota={cuota} onPay={onPay} onAssignBenefit={onAssignBenefit} onAssignScholarship={onAssignScholarship} extraActions={extraActions} className={layout.summary} />
            </div>
          </div>
          <ReceiptsCard
            cuotaId={cuota.cuota_id}
            fallbackSocio={cuota?.socio}
            onOpen={(comprobante) => setSelectedId(comprobante.comprobante_id)}
            className={layout.receipts}
          />
        </div>

        <ComprobanteDetailModal
          comprobanteId={selectedId}
          opened={Boolean(selectedId)}
          onClose={() => setSelectedId(null)}
          onChanged={onChanged}
          readOnly={readOnly}
        />
        <RemoveCuotaItemModal
          cuota={removingItem ? cuota : null}
          item={removingItem}
          onClose={() => setRemovingItem(null)}
          onRemoved={onChanged}
        />
      </td>
    </tr>
  )
}

export default CuotaDetailPanel
