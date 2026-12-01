"use client"

import { useEffect, useState } from "react"
import Link from "next/link"
import { AlertTriangle, ChevronRight, Loader2 } from "lucide-react"
import { toast } from "sonner"
import { AdminLayout, HealthDot, MonthSelector, StatusBadge, currentMonth, marginTone, mxn, pct } from "@/components/admin/admin-layout"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import {
  getAdminSettings,
  listAdminAlerts,
  listAdminBusinesses,
  listAdminReceivables,
  type AdminAlert,
  type AdminBusiness,
  type AdminBusinessList,
  type AdminSettings,
  type Receivable,
} from "@/lib/api"
import { SavingsCalculator, Simulator } from "@/components/admin/simulator"
import { cn } from "@/lib/utils"
import { NewBusinessDialog } from "@/components/admin/new-business-dialog"
import { PayInvoiceDialog } from "@/components/admin/pay-invoice-dialog"

function sinceLabel(iso: string | null) {
  if (!iso) return "Nunca"
  const days = Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000)
  if (days <= 0) return "Hoy"
  if (days === 1) return "Ayer"
  return `Hace ${days} días`
}

function simulatorDefaults(businesses: AdminBusiness[], settings: AdminSettings | null) {
  const active = businesses.filter((business) => !business.is_blocked)
  const calls = active.reduce((sum, business) => sum + business.stats.calls, 0)
  const minutes = active.reduce((sum, business) => sum + business.stats.minutes, 0)
  const usd = active.reduce((sum, business) => sum + business.stats.gemini_usd + business.stats.twilio_usd, 0)
  // Without real calls yet, project a typical small restaurant instead of showing zeros.
  const enough = calls >= 20 * Math.max(active.length, 1)
  return {
    businesses: Math.max(active.length, 1),
    calls: enough ? Math.round(calls / Math.max(active.length, 1)) : 300,
    minutes: enough ? Math.round((minutes / calls) * 10) / 10 || 2 : 2,
    costPerMinUsd: enough && usd ? Math.round((usd / minutes) * 10000) / 10000 : settings?.est_cost_per_min_usd ?? 0.035,
    base: settings?.base_mxn ?? 500,
    markup: settings?.markup ?? 1.5,
  }
}

function alertText(alert: AdminAlert) {
  if (alert.type === "cost") return `Costo de ${mxn.format(alert.cost_mxn ?? 0)} (promedio ${mxn.format(alert.average_mxn ?? 0)})`
  if (alert.type === "repeat_caller") return `${alert.phone_number} llamó ${alert.calls} veces`
  return "Llamada cortada por duración máxima"
}

function AlertsCard({ alerts }: { alerts: AdminAlert[] }) {
  if (!alerts.length) return null
  return (
    <Card className="rounded-2xl border-warning/40 py-0">
      <CardContent className="p-5 sm:p-6">
        <h2 className="mb-3 flex items-center gap-2 text-sm font-medium"><AlertTriangle className="h-4 w-4 text-warning" />Alertas</h2>
        <ul className="divide-y divide-border text-sm">
          {alerts.slice(0, 12).map((alert, index) => (
            <li key={`${alert.type}-${alert.business_id}-${alert.date}-${index}`} className="flex flex-col gap-1 py-2 sm:flex-row sm:items-center sm:justify-between">
              <span className="min-w-0">
                <Link href={`/admin/negocio?id=${alert.business_id}`} className="font-medium hover:underline">{alert.business_name}</Link>
                <span className="text-muted-foreground"> · {alertText(alert)}</span>
              </span>
              <span className="shrink-0 text-xs text-muted-foreground tabular-nums">{alert.date}</span>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  )
}

function ReceivablesCard({ items, dunningDays, onPaid }: { items: Receivable[]; dunningDays: number; onPaid: () => void }) {
  const [paying, setPaying] = useState<Receivable | null>(null)
  if (!items.length) return null
  return (
    <Card className="rounded-2xl border-border py-0">
      <CardContent className="p-5 sm:p-6">
        <h2 className="mb-3 text-sm font-medium">Por cobrar</h2>
        <ul className="divide-y divide-border text-sm">
          {items.map((item) => (
            <li key={item.id} className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="min-w-0">
                <Link href={`/admin/negocio?id=${item.business_id}`} className="font-medium hover:underline">{item.business_name}</Link>
                <p className="text-xs text-muted-foreground tabular-nums">
                  {item.month} · {mxn.format(item.total_mxn)} ·{" "}
                  <span className={cn(item.days_overdue > dunningDays ? "text-destructive" : item.days_overdue > 0 ? "text-warning" : "")}>
                    {item.days_overdue ? `${item.days_overdue} días de atraso` : "Al corriente"}
                  </span>
                  {item.is_blocked ? " · Bloqueado" : ""}
                </p>
              </div>
              <Button variant="outline" className="h-11 rounded-xl" onClick={() => setPaying(item)}>Marcar pagado</Button>
            </li>
          ))}
        </ul>
        <PayInvoiceDialog invoice={paying} onClose={() => setPaying(null)} onPaid={() => { setPaying(null); onPaid() }} />
      </CardContent>
    </Card>
  )
}

export default function AdminPage() {
  const [month, setMonth] = useState(currentMonth)
  const [data, setData] = useState<AdminBusinessList | null>(null)
  const [error, setError] = useState("")
  const [reloadKey, setReloadKey] = useState(0)
  const [alerts, setAlerts] = useState<AdminAlert[]>([])
  const [receivables, setReceivables] = useState<{ items: Receivable[]; dunning_days: number } | null>(null)

  const [settings, setSettings] = useState<AdminSettings | null>(null)
  useEffect(() => { getAdminSettings().then(setSettings).catch(() => undefined) }, [])
  useEffect(() => { listAdminAlerts().then((result) => setAlerts(result.items)).catch(() => undefined) }, [])
  useEffect(() => {
    listAdminReceivables().then(setReceivables).catch((reason) => toast.error(reason instanceof Error ? reason.message : "No se pudo cargar la cobranza."))
  }, [reloadKey])

  useEffect(() => {
    setError("")
    listAdminBusinesses(month).then(setData).catch((reason) => setError(reason instanceof Error ? reason.message : "No se pudo cargar."))
  }, [month, reloadKey])

  const totals = data?.totals
  const tiles = [
    { label: "Ingreso del mes", value: totals ? mxn.format(totals.charge_mxn) : "—", sub: totals ? `${mxn.format(totals.base_mxn)} base · ${mxn.format(totals.usage_mxn)} uso` : "" },
    { label: "Costo", value: totals ? mxn.format(totals.provider_mxn) : "—", sub: "Twilio + Gemini + números" },
    { label: "Margen", value: totals ? mxn.format(totals.margin_mxn) : "—", tone: totals ? marginTone(totals.margin_mxn) : "", sub: totals && totals.charge_mxn ? pct.format(totals.margin_mxn / totals.charge_mxn) : "" },
    { label: "Por cobrar", value: totals ? mxn.format(totals.owed_mxn) : "—", tone: totals && totals.owed_mxn > 0 ? "text-warning" : "", sub: "Meses cerrados sin pagar" },
    { label: "Negocios activos", value: totals ? `${totals.active}` : "—", sub: totals && totals.blocked ? `${totals.blocked} bloqueados` : "" },
    { label: "Llamadas", value: totals ? totals.calls.toLocaleString("es-MX") : "—", sub: totals ? `${totals.minutes.toLocaleString("es-MX")} min` : "" },
    { label: "Pedidos por voz", value: totals ? totals.orders.toLocaleString("es-MX") : "—", sub: totals && totals.calls ? `${pct.format(totals.orders / totals.calls)} de las llamadas` : "" },
    { label: "Ventas de los negocios", value: totals ? mxn.format(totals.order_revenue_mxn) : "—", sub: "Pedidos del mes" },
  ]
  const simInitial = simulatorDefaults(data?.businesses ?? [], settings)
  const estimatedFee = settings
    ? simInitial.base + simInitial.calls * simInitial.minutes * simInitial.costPerMinUsd * settings.usd_mxn * simInitial.markup
    : 0

  return (
    <AdminLayout>
      <div className="space-y-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <h1 className="text-2xl font-semibold tracking-tight">Negocios</h1>
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
            <MonthSelector month={month} onChange={(value) => { setData(null); setMonth(value) }} />
            <NewBusinessDialog onCreated={() => setReloadKey((key) => key + 1)} />
          </div>
        </div>

        {error ? <p className="rounded-xl border border-destructive/30 bg-destructive/10 p-4 text-sm text-destructive">{error}</p> : null}

        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          {tiles.map((tile) => (
            <Card key={tile.label} className="gap-0 rounded-2xl border-border py-0">
              <CardContent className="p-4 sm:p-5">
                <p className="text-xs text-muted-foreground sm:text-sm">{tile.label}</p>
                <p className={cn("mt-1 text-xl font-semibold tracking-tight tabular-nums sm:text-2xl", tile.tone)}>{tile.value}</p>
                {tile.sub ? <p className="mt-1 truncate text-xs text-muted-foreground tabular-nums">{tile.sub}</p> : null}
              </CardContent>
            </Card>
          ))}
        </div>

        <div className="grid gap-6 lg:grid-cols-2">
          <AlertsCard alerts={alerts} />
          {receivables ? (
            <ReceivablesCard items={receivables.items} dunningDays={receivables.dunning_days} onPaid={() => setReloadKey((key) => key + 1)} />
          ) : null}
        </div>

        {!data ? (
          <p className="py-10 text-center text-sm text-muted-foreground">{error ? "" : "Cargando…"}</p>
        ) : data.businesses.length === 0 ? (
          <p className="py-10 text-center text-sm text-muted-foreground">Sin negocios.</p>
        ) : (
          <>
            <ul className="space-y-3 md:hidden">
              {data.businesses.map((business) => (
                <li key={business.id}>
                  <Link href={`/admin/negocio?id=${business.id}`} className="block rounded-2xl border border-border bg-card p-4 transition-colors hover:bg-accent">
                    <div className="flex items-start justify-between gap-3">
                      <div className="flex min-w-0 items-start gap-2">
                        <span className="mt-1.5"><HealthDot level={business.health.level} signals={business.health.signals} /></span>
                        <div className="min-w-0">
                          <p className="truncate font-medium">{business.name}</p>
                          <p className="mt-0.5 text-xs text-muted-foreground tabular-nums">{business.stats.calls} llamadas · {business.stats.orders} pedidos · {sinceLabel(business.last_call_at)}</p>
                          {business.health.signals.length ? <p className="mt-0.5 text-xs text-warning">{business.health.signals.join(" · ")}</p> : null}
                        </div>
                      </div>
                      <StatusBadge blocked={business.is_blocked} />
                    </div>
                    <dl className="mt-4 grid grid-cols-3 gap-2 text-sm">
                      <div><dt className="text-xs text-muted-foreground">Cobro</dt><dd className="mt-0.5 font-medium tabular-nums">{mxn.format(business.stats.charge_mxn)}</dd></div>
                      <div><dt className="text-xs text-muted-foreground">Margen</dt><dd className={cn("mt-0.5 font-medium tabular-nums", marginTone(business.stats.margin_mxn))}>{mxn.format(business.stats.margin_mxn)}</dd></div>
                      <div><dt className="text-xs text-muted-foreground">Debe</dt><dd className={cn("mt-0.5 font-medium tabular-nums", business.owed_mxn > 0 && "text-warning")}>{mxn.format(business.owed_mxn)}</dd></div>
                    </dl>
                  </Link>
                </li>
              ))}
            </ul>

            <Card className="hidden overflow-hidden rounded-2xl border-border py-0 md:block">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="pl-5">Negocio</TableHead>
                    <TableHead>Salud</TableHead>
                    <TableHead>Estado</TableHead>
                    <TableHead>Última llamada</TableHead>
                    <TableHead className="text-right">Llamadas</TableHead>
                    <TableHead className="text-right">Conversión</TableHead>
                    <TableHead className="text-right">Cobro</TableHead>
                    <TableHead className="text-right">Margen</TableHead>
                    <TableHead className="text-right">Debe</TableHead>
                    <TableHead className="w-12 pr-5"><span className="sr-only">Detalle</span></TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.businesses.map((business) => (
                    <TableRow key={business.id}>
                      <TableCell className="pl-5">
                        <Link href={`/admin/negocio?id=${business.id}`} className="font-medium hover:underline">{business.name}</Link>
                        <p className="text-xs text-muted-foreground tabular-nums">{business.twilio_phone_number ?? "Sin número"}</p>
                      </TableCell>
                      <TableCell>
                        <div className="flex items-center gap-2">
                          <HealthDot level={business.health.level} signals={business.health.signals} />
                          <span className="max-w-40 truncate text-xs text-muted-foreground">{business.health.signals.join(" · ")}</span>
                        </div>
                      </TableCell>
                      <TableCell><StatusBadge blocked={business.is_blocked} /></TableCell>
                      <TableCell className="text-sm text-muted-foreground">{sinceLabel(business.last_call_at)}</TableCell>
                      <TableCell className="text-right tabular-nums">{business.stats.calls.toLocaleString("es-MX")}</TableCell>
                      <TableCell className="text-right tabular-nums">{business.stats.calls ? pct.format(business.health.conversion) : "—"}</TableCell>
                      <TableCell className="text-right tabular-nums">{mxn.format(business.stats.charge_mxn)}</TableCell>
                      <TableCell className={cn("text-right font-medium tabular-nums", marginTone(business.stats.margin_mxn))}>{mxn.format(business.stats.margin_mxn)}</TableCell>
                      <TableCell className={cn("text-right tabular-nums", business.owed_mxn > 0 ? "font-medium text-warning" : "text-muted-foreground")}>{mxn.format(business.owed_mxn)}</TableCell>
                      <TableCell className="pr-5">
                        <Link href={`/admin/negocio?id=${business.id}`} className="inline-flex size-9 items-center justify-center rounded-xl hover:bg-accent">
                          <ChevronRight className="h-4 w-4" /><span className="sr-only">Ver {business.name}</span>
                        </Link>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </Card>
          </>
        )}

        {data && settings ? (
          <div className="grid gap-6 xl:grid-cols-2">
            <Simulator
              key={`${month}-${data.businesses.length}`}
              title="Simulador de precios"
              initial={simInitial}
              current={{ base: settings.base_mxn, markup: settings.markup }}
              usdMxn={settings.usd_mxn}
              showBusinesses
            />
            <SavingsCalculator fee={Math.round(estimatedFee)} />
          </div>
        ) : !settings ? (
          <p className="flex justify-center py-4"><Loader2 className="h-4 w-4 animate-spin text-muted-foreground" /></p>
        ) : null}
      </div>
    </AdminLayout>
  )
}
