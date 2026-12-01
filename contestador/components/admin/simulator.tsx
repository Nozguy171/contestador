"use client"

import { useMemo, useState } from "react"
import { RotateCcw } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { cn } from "@/lib/utils"
import { marginTone, mxn, pct } from "./admin-layout"

export interface SimulatorValues {
  businesses: number
  calls: number
  minutes: number
  costPerMinUsd: number
  base: number
  markup: number
}

interface SimulatorProps {
  initial: SimulatorValues
  /** Pricing currently in effect, to show how much the simulated price moves revenue. */
  current: { base: number; markup: number }
  usdMxn: number
  showBusinesses?: boolean
  title?: string
}

function project(values: SimulatorValues, usdMxn: number) {
  const minutes = values.calls * values.minutes
  const costPerBusiness = minutes * values.costPerMinUsd * usdMxn
  const chargePerBusiness = values.base + costPerBusiness * values.markup
  const n = Math.max(values.businesses, 0)
  return {
    cost: costPerBusiness * n,
    charge: chargePerBusiness * n,
    margin: (chargePerBusiness - costPerBusiness) * n,
    marginRatio: chargePerBusiness ? (chargePerBusiness - costPerBusiness) / chargePerBusiness : 0,
    chargePerBusiness,
    chargePerCall: values.calls ? (chargePerBusiness - values.base) / values.calls : 0,
    costPerCall: values.calls ? costPerBusiness / values.calls : 0,
  }
}

const FIELDS: Array<{ key: keyof SimulatorValues; label: string; step: string; min: string; suffix?: string }> = [
  { key: "businesses", label: "Negocios", step: "1", min: "0" },
  { key: "calls", label: "Llamadas al mes", step: "10", min: "0" },
  { key: "minutes", label: "Minutos por llamada", step: "0.5", min: "0" },
  { key: "costPerMinUsd", label: "Costo por minuto (USD)", step: "0.001", min: "0" },
  { key: "base", label: "Base mensual (MXN)", step: "50", min: "0" },
  { key: "markup", label: "Multiplicador", step: "0.1", min: "1" },
]

export function Simulator({ initial, current, usdMxn, showBusinesses = false, title = "Simulador" }: SimulatorProps) {
  const [values, setValues] = useState(initial)
  const sim = useMemo(() => project(values, usdMxn), [values, usdMxn])
  const now = useMemo(() => project({ ...values, base: current.base, markup: current.markup }, usdMxn), [values, current, usdMxn])
  const delta = sim.margin - now.margin
  const priceChanged = values.base !== current.base || values.markup !== current.markup

  const fields = FIELDS.filter((field) => showBusinesses || field.key !== "businesses")
  const perBusiness = showBusinesses && values.businesses !== 1

  return (
    <Card className="rounded-2xl border-border">
      <CardContent className="space-y-6 p-5 sm:p-6">
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-base font-semibold">{title}</h2>
          <Button variant="ghost" size="sm" className="h-11 rounded-xl" onClick={() => setValues(initial)}>
            <RotateCcw className="h-4 w-4" />Restablecer
          </Button>
        </div>

        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          {fields.map((field) => (
            <div key={field.key} className="space-y-1.5">
              <Label htmlFor={`sim-${field.key}`} className="text-xs text-muted-foreground">{field.label}</Label>
              <Input
                id={`sim-${field.key}`}
                type="number"
                inputMode="decimal"
                step={field.step}
                min={field.min}
                value={Number.isFinite(values[field.key]) ? values[field.key] : ""}
                onChange={(event) => setValues({ ...values, [field.key]: Number(event.target.value) || 0 })}
                className="h-11 rounded-xl tabular-nums"
              />
            </div>
          ))}
        </div>

        <div className="grid gap-3 sm:grid-cols-4">
          {[
            { label: perBusiness ? "Cobro total" : "Cobro", value: mxn.format(sim.charge) },
            { label: "Costo", value: mxn.format(sim.cost) },
            { label: "Margen", value: mxn.format(sim.margin), tone: marginTone(sim.margin) },
            { label: "Margen %", value: pct.format(sim.marginRatio) },
          ].map((item) => (
            <div key={item.label} className="rounded-xl bg-muted/60 p-4">
              <p className="text-xs text-muted-foreground">{item.label}</p>
              <p className={cn("mt-1 text-xl font-semibold tabular-nums", item.tone)}>{item.value}</p>
            </div>
          ))}
        </div>

        <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm sm:grid-cols-4">
          <div><dt className="text-muted-foreground">Cobro por negocio</dt><dd className="font-medium tabular-nums">{mxn.format(sim.chargePerBusiness)}</dd></div>
          <div><dt className="text-muted-foreground">Le cobras por llamada</dt><dd className="font-medium tabular-nums">{mxn.format(sim.chargePerCall)}</dd></div>
          <div><dt className="text-muted-foreground">Te cuesta por llamada</dt><dd className="font-medium tabular-nums">{mxn.format(sim.costPerCall)}</dd></div>
          <div>
            <dt className="text-muted-foreground">Vs precio actual</dt>
            <dd className={cn("font-medium tabular-nums", priceChanged ? marginTone(delta) : "text-muted-foreground")}>
              {priceChanged ? `${delta >= 0 ? "+" : ""}${mxn.format(delta)}` : "Sin cambio"}
            </dd>
          </div>
        </dl>
      </CardContent>
    </Card>
  )
}

const SAVINGS_FIELDS = [
  { key: "missedPerDay", label: "Llamadas perdidas al día", step: "1" },
  { key: "ticket", label: "Ticket promedio (MXN)", step: "10" },
  { key: "conversion", label: "% que habría pedido", step: "5" },
  { key: "days", label: "Días abiertos al mes", step: "1" },
] as const

type SavingsValues = Record<(typeof SAVINGS_FIELDS)[number]["key"], number>

/** Pitch for a prospect: sales lost to unanswered calls vs. what the service would cost them. */
export function SavingsCalculator({ fee }: { fee: number }) {
  const initial: SavingsValues = { missedPerDay: 8, ticket: 250, conversion: 60, days: 30 }
  const [values, setValues] = useState(initial)
  const recovered = values.missedPerDay * values.days * (values.conversion / 100) * values.ticket
  const net = recovered - fee

  return (
    <Card className="rounded-2xl border-border">
      <CardContent className="space-y-6 p-5 sm:p-6">
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-base font-semibold">Calculadora para el prospecto</h2>
          <Button variant="ghost" size="sm" className="h-11 rounded-xl" onClick={() => setValues(initial)}>
            <RotateCcw className="h-4 w-4" />Restablecer
          </Button>
        </div>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {SAVINGS_FIELDS.map((field) => (
            <div key={field.key} className="space-y-1.5">
              <Label htmlFor={`sav-${field.key}`} className="text-xs text-muted-foreground">{field.label}</Label>
              <Input
                id={`sav-${field.key}`}
                type="number"
                inputMode="decimal"
                min="0"
                step={field.step}
                value={values[field.key]}
                onChange={(event) => setValues({ ...values, [field.key]: Number(event.target.value) || 0 })}
                className="h-11 rounded-xl tabular-nums"
              />
            </div>
          ))}
        </div>
        <div className="grid gap-3 sm:grid-cols-3">
          {[
            { label: "Ventas que recupera al mes", value: mxn.format(recovered) },
            { label: "Cuota estimada", value: mxn.format(fee) },
            { label: "Le queda", value: mxn.format(net), tone: marginTone(net) },
          ].map((item) => (
            <div key={item.label} className="rounded-xl bg-muted/60 p-4">
              <p className="text-xs text-muted-foreground">{item.label}</p>
              <p className={cn("mt-1 text-xl font-semibold tabular-nums", item.tone)}>{item.value}</p>
            </div>
          ))}
        </div>
        {fee > 0 && recovered > 0 ? (
          <p className="text-sm text-muted-foreground tabular-nums">Por cada peso de cuota recupera {mxn.format(recovered / fee)}.</p>
        ) : null}
      </CardContent>
    </Card>
  )
}
