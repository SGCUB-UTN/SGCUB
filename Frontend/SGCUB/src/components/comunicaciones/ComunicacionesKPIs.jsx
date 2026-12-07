import { KpiColumn, KpiGrid } from '../shared/Kpi'
import { PANEL_BODY_CLASS, PANEL_CLASS, PANEL_HEADING_CLASS } from '../shared/panel'
import SectionHeading from '../shared/SectionHeading'
import StatusBadge from '../shared/StatusBadge'
import MailQuota from './MailQuota'

const formatDateTime = (iso) =>
  new Date(iso).toLocaleString('es-AR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })

const plural = (count, singular, pluralForm) => `${count} ${count === 1 ? singular : pluralForm}`

export default function ComunicacionesKPIs({ kpis, onOpenExcluded }) {
  const porCanal = kpis?.por_canal ?? {}
  const entregados = Number(porCanal.mail_enviados ?? 0)
  const fallidos = Number(porCanal.mail_fallidos ?? 0)
  const resueltos = entregados + fallidos
  const tasaEntrega = resueltos > 0 ? Math.round((entregados / resueltos) * 1000) / 10 : 0

  const cobertura = kpis?.cobertura ?? {}
  const padronTotal = Number(cobertura.padron_total ?? 0)
  const conEmail = Number(cobertura.con_email ?? 0)
  const sinEmail = Number(cobertura.sin_email ?? Math.max(0, padronTotal - conEmail))

  const remitente = kpis?.remitente ?? {}
  const emailRemitente = remitente.email_remitente || ''
  const smtpConfigurado = Boolean(remitente.smtp_configurado)
  const cupo = kpis?.cuota_diaria

  return (
    <section className={PANEL_CLASS} aria-labelledby="mail-kpis-title">
      <SectionHeading
        id="mail-kpis-title"
        icon="mail"
        title="Estado y alcance del mail"
        className={PANEL_HEADING_CLASS}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {emailRemitente && (
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-surface-container text-xs font-medium text-on-surface-variant border border-outline-variant/40">
                <span>Remitente: <strong className="font-semibold text-on-surface">{emailRemitente}</strong></span>
              </span>
            )}
            <StatusBadge
              badge={{
                label: smtpConfigurado ? 'Envío activo' : 'Sin credenciales de envío',
                tono: smtpConfigurado ? 'ok' : 'alerta',
                icon: smtpConfigurado ? 'check_circle' : 'warning',
              }}
            />
          </div>
        }
      />

      <div className={`${PANEL_BODY_CLASS} flex flex-col gap-4`}>
        {cupo?.pausado_hasta && (
          <div role="alert" className="rounded-md border border-error/30 bg-error-container/40 px-3 py-2 text-sm text-on-error-container">
            El envío está pausado hasta las {formatDateTime(cupo.pausado_hasta)}. {cupo.motivo_pausa}
          </div>
        )}
        <KpiGrid columns={3}>
          <KpiColumn
            label="Mails entregados"
            value={resueltos > 0 ? `${tasaEntrega}%` : '—'}
            caption={
              resueltos > 0
                ? `${entregados} de ${plural(resueltos, 'mail con resultado', 'mails con resultado')}`
                : 'Todavía no hay mails con resultado'
            }
          />
          <KpiColumn
            label="Mails fallidos"
            value={fallidos}
            tone={fallidos > 0 ? 'text-error' : 'text-on-surface'}
            caption={
              fallidos > 0
                ? 'Ver en tabla de historial'
                : 'Ningún mail rechazado'
            }
          />
          <KpiColumn
            label="Socios sin email"
            value={sinEmail}
            tone={sinEmail > 0 ? 'text-amber-700' : 'text-on-surface'}
            caption={
              <>
                {padronTotal > 0 ? `${conEmail} de ${padronTotal} activos con email` : 'Sin socios activos'}
                {sinEmail > 0 && onOpenExcluded && (
                  <>
                    {' · '}
                    <button
                      type="button"
                      onClick={onOpenExcluded}
                      className="font-semibold text-primary hover:underline cursor-pointer"
                    >
                      Ver quiénes
                    </button>
                  </>
                )}
              </>
            }
          />
        </KpiGrid>
      </div>

      {cupo && (
        <div className={`${PANEL_BODY_CLASS} border-t border-outline-variant/30`}>
          <MailQuota cupo={cupo} />
        </div>
      )}
    </section>
  )
}
