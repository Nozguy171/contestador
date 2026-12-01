"use client"

import { useEffect, useState } from "react"
import { Printer } from "lucide-react"
import { DashboardLayout } from "@/components/dashboard/dashboard-layout"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { getCashReport, type CashReport, type CashReportRow } from "@/lib/api"
import { orderSourceLabel } from "@/lib/order-status"
import type { Order } from "@/lib/types"

function money(amount: number) {
  return new Intl.NumberFormat("es-MX", { style: "currency", currency: "MXN" }).format(amount)
}

const paymentLabel: Record<string, string> = { cash: "Efectivo", card: "Tarjeta", online: "Pago en línea" }

function channelLabel(key: string) {
  return key === "pos" ? "Mostrador (POS)" : orderSourceLabel(key as Order["source"])
}

function Rows({ rows, label }: { rows: CashReportRow[]; label: (key: string) => string }) {
  if (!rows.length) return <p className="text-sm text-muted-foreground">Sin ventas</p>
  return (
    <div className="divide-y divide-border">
      {rows.map((row) => (
        <div key={row.key} className="flex items-start justify-between gap-3 py-2 text-sm">
          <div>
            <p className="font-medium">{label(row.key)}</p>
            <p className="text-xs text-muted-foreground">
              {row.count} {row.count === 1 ? "pedido" : "pedidos"}
              {row.commission != null ? ` · comisión ${row.commission_pct}%: -${money(row.commission)}` : ""}
            </p>
          </div>
          <div className="text-right">
            <p className="font-semibold">{money(row.total)}</p>
            {row.net != null ? <p className="text-xs text-muted-foreground">Te queda {money(row.net)}</p> : null}
          </div>
        </div>
      ))}
    </div>
  )
}

export default function CashReportPage() {
  const [date, setDate] = useState("")
  const [report, setReport] = useState<CashReport | null>(null)
  const [error, setError] = useState("")

  useEffect(() => {
    let active = true
    setError("")
    getCashReport(date || undefined)
      .then((data) => {
        if (!active) return
        setReport(data)
        if (!date) setDate(data.date)
      })
      .catch((reason) => active && setError(reason instanceof Error ? reason.message : "No se pudo cargar el corte."))
    return () => {
      active = false
    }
  }, [date])

  return (
    <DashboardLayout>
      <div className="space-y-6">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">Corte de caja</h1>
            {report ? <p className="text-sm text-muted-foreground">{report.orders} pedidos · {money(report.total)}{report.cancelled ? ` · ${report.cancelled} cancelados` : ""}</p> : null}
          </div>
          <div className="flex gap-2 print:hidden">
            <Input type="date" value={date} onChange={(event) => setDate(event.target.value)} className="w-auto rounded-xl" aria-label="Día" />
            <Button variant="outline" className="rounded-xl" onClick={() => window.print()}><Printer className="mr-2 h-4 w-4" />Imprimir</Button>
          </div>
        </div>

        {error ? <p className="rounded-xl bg-destructive/10 p-3 text-sm text-destructive">{error}</p> : null}

        {report ? (
          <div className="grid gap-4 lg:grid-cols-3">
            <Card>
              <CardHeader><CardTitle className="text-base">Por forma de pago</CardTitle></CardHeader>
              <CardContent><Rows rows={report.by_payment} label={(key) => paymentLabel[key] ?? key} /></CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle className="text-base">Por canal</CardTitle></CardHeader>
              <CardContent><Rows rows={report.by_channel} label={channelLabel} /></CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle className="text-base">Por repartidor</CardTitle></CardHeader>
              <CardContent>
                {report.by_driver.length ? (
                  <div className="divide-y divide-border">
                    {report.by_driver.map((driver) => (
                      <div key={`${driver.name}-${driver.phone}`} className="space-y-1 py-2 text-sm">
                        <div className="flex justify-between gap-3">
                          <p className="font-medium">{driver.name}</p>
                          <p className="font-semibold">{money(driver.total)}</p>
                        </div>
                        <p className="text-xs text-muted-foreground">
                          {driver.count} {driver.count === 1 ? "entrega" : "entregas"}{driver.pending ? ` · ${driver.pending} sin entregar` : ""}
                        </p>
                        <p>Debe entregar en efectivo: <span className="font-semibold">{money(driver.cash_expected)}</span></p>
                        {driver.change_to_carry > 0 ? <p className="text-xs text-muted-foreground">Cambio que llevó: {money(driver.change_to_carry)}</p> : null}
                      </div>
                    ))}
                  </div>
                ) : <p className="text-sm text-muted-foreground">Sin repartos</p>}
              </CardContent>
            </Card>
          </div>
        ) : !error ? <p className="text-sm text-muted-foreground">Cargando...</p> : null}
      </div>
    </DashboardLayout>
  )
}
