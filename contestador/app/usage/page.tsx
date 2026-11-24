"use client"

import { useEffect, useMemo, useState } from "react"
import { DashboardLayout } from "@/components/dashboard/dashboard-layout"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { getUsage, type UsageSummary } from "@/lib/api"
import { ChevronLeft, ChevronRight } from "lucide-react"

const mxn = new Intl.NumberFormat("es-MX", { style: "currency", currency: "MXN" })
const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 4 })

function shiftMonth(month: string, delta: number) {
  const [year, value] = month.split("-").map(Number)
  const date = new Date(Date.UTC(year, value - 1 + delta, 1))
  return `${date.getUTCFullYear()}-${String(date.getUTCMonth() + 1).padStart(2, "0")}`
}

function monthLabel(month: string) {
  const [year, value] = month.split("-").map(Number)
  return new Date(Date.UTC(year, value - 1, 15)).toLocaleDateString("es-MX", { month: "long", year: "numeric", timeZone: "UTC" })
}

export default function UsagePage() {
  const [month, setMonth] = useState(() => new Date().toISOString().slice(0, 7))
  const [data, setData] = useState<UsageSummary | null>(null)
  const [error, setError] = useState("")

  useEffect(() => {
    setData(null)
    setError("")
    getUsage(month).then(setData).catch((reason) => setError(reason instanceof Error ? reason.message : "No se pudo cargar el consumo."))
  }, [month])

  const maxCharge = useMemo(() => Math.max(0.01, ...(data?.daily.map((day) => day.charge_mxn) ?? [0])), [data])
  const isCurrentMonth = month === new Date().toISOString().slice(0, 7)

  return (
    <DashboardLayout>
      <div className="space-y-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">Consumo</h1>
            <p className="mt-1 text-sm text-muted-foreground first-letter:uppercase">{monthLabel(month)}</p>
          </div>
          <div className="flex items-center gap-2">
            <Button variant="outline" size="icon" className="rounded-xl" onClick={() => setMonth(shiftMonth(month, -1))}>
              <ChevronLeft className="h-4 w-4" /><span className="sr-only">Mes anterior</span>
            </Button>
            <Button variant="outline" size="icon" className="rounded-xl" disabled={isCurrentMonth} onClick={() => setMonth(shiftMonth(month, 1))}>
              <ChevronRight className="h-4 w-4" /><span className="sr-only">Mes siguiente</span>
            </Button>
          </div>
        </div>

        {error ? <p className="rounded-xl border border-destructive/30 bg-destructive/10 p-4 text-sm text-destructive">{error}</p> : null}

        <Card className="overflow-hidden border-border">
          <CardContent className="grid gap-6 p-6 sm:grid-cols-[1.2fr_1fr]">
            <div>
              <p className="text-sm text-muted-foreground">{isCurrentMonth ? "Total estimado del mes" : "Total del mes"}</p>
              <p className="mt-2 text-4xl font-semibold tracking-tight tabular-nums">{data ? mxn.format(data.total_mxn) : "—"}</p>
            </div>
            <dl className="grid grid-cols-2 gap-4 text-sm">
              <div><dt className="text-muted-foreground">Plan</dt><dd className="mt-1 font-medium tabular-nums">{data ? mxn.format(data.base_mxn) : "—"}</dd></div>
              <div><dt className="text-muted-foreground">Uso de llamadas</dt><dd className="mt-1 font-medium tabular-nums">{data ? mxn.format(data.usage_mxn) : "—"}</dd></div>
              <div><dt className="text-muted-foreground">Llamadas</dt><dd className="mt-1 font-medium tabular-nums">{data?.calls ?? "—"}</dd></div>
              <div><dt className="text-muted-foreground">Minutos</dt><dd className="mt-1 font-medium tabular-nums">{data?.minutes ?? "—"}</dd></div>
            </dl>
          </CardContent>
        </Card>

        <Card className="border-border">
          <CardContent className="p-6">
            <p className="mb-4 text-sm font-medium">Uso por día</p>
            {data && data.daily.length ? (
              <div className="flex h-44 items-end gap-1 pb-6">
                {data.daily.map((day) => (
                  <div key={day.date} className="group relative flex h-full flex-1 flex-col items-center justify-end" title={`${day.date}: ${day.calls} llamadas, ${mxn.format(day.charge_mxn)}`}>
                    <div className="w-full max-w-8 rounded-t-md bg-brand/80 transition-colors group-hover:bg-brand" style={{ height: `${Math.max(4, (day.charge_mxn / maxCharge) * 100)}%` }} />
                    <span className="mt-2 text-[10px] text-muted-foreground tabular-nums">{Number(day.date.slice(8))}</span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="py-10 text-center text-sm text-muted-foreground">{data ? "Sin llamadas este mes." : "Cargando…"}</p>
            )}
            {data && data.calls_without_cost > 0 ? (
              <p className="mt-4 text-xs text-muted-foreground">{data.calls_without_cost} llamadas aún sin costo final de la compañía telefónica.</p>
            ) : null}
          </CardContent>
        </Card>

        {data?.internal ? (
          <Card className="border-dashed border-border">
            <CardContent className="p-6">
              <p className="mb-4 text-sm font-medium">Costos internos</p>
              <dl className="grid grid-cols-2 gap-4 text-sm sm:grid-cols-4">
                <div><dt className="text-muted-foreground">Twilio</dt><dd className="mt-1 font-medium tabular-nums">{usd.format(data.internal.twilio_usd)}</dd></div>
                <div><dt className="text-muted-foreground">Gemini (lista)</dt><dd className="mt-1 font-medium tabular-nums">{usd.format(data.internal.gemini_usd)}</dd></div>
                <div><dt className="text-muted-foreground">Costo total</dt><dd className="mt-1 font-medium tabular-nums">{mxn.format(data.internal.provider_mxn)}</dd></div>
                <div><dt className="text-muted-foreground">Margen</dt><dd className="mt-1 font-medium tabular-nums">{mxn.format(data.internal.margin_mxn)}</dd></div>
              </dl>
              <p className="mt-4 text-xs text-muted-foreground">Tipo de cambio {data.internal.usd_mxn} · Multiplicador ×{data.internal.markup}</p>
            </CardContent>
          </Card>
        ) : null}
      </div>
    </DashboardLayout>
  )
}
