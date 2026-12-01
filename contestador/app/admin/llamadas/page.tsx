"use client"

import { useEffect, useState } from "react"
import { Loader2 } from "lucide-react"
import { AdminLayout } from "@/components/admin/admin-layout"
import { CallDetailSheet } from "@/components/admin/call-detail-sheet"
import { Card } from "@/components/ui/card"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { listAdminProblemCalls, type AdminCall } from "@/lib/api"

function when(iso: string) {
  return new Date(iso).toLocaleString("es-MX", { timeZone: "America/Tijuana", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })
}

function duration(seconds: number | null) {
  if (!seconds) return "—"
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`
}

export default function AdminCallsPage() {
  const [days, setDays] = useState("7")
  const [data, setData] = useState<{ items: AdminCall[]; labels: Record<string, string> } | null>(null)
  const [error, setError] = useState("")
  const [selected, setSelected] = useState<number | null>(null)
  const [reason, setReason] = useState("all")

  useEffect(() => {
    setData(null)
    setError("")
    listAdminProblemCalls(Number(days)).then(setData).catch((cause) => setError(cause instanceof Error ? cause.message : "No se pudo cargar."))
  }, [days])

  const items = (data?.items ?? []).filter((call) => reason === "all" || call.reasons.includes(reason))

  return (
    <AdminLayout>
      <div className="space-y-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <h1 className="text-2xl font-semibold tracking-tight">Llamadas con problemas</h1>
          <div className="grid grid-cols-2 gap-2 sm:flex">
            <Select value={reason} onValueChange={setReason}>
              <SelectTrigger className="h-11 rounded-xl sm:w-48" aria-label="Motivo"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="all">Todos los motivos</SelectItem>
                {Object.entries(data?.labels ?? {}).map(([key, label]) => (
                  <SelectItem key={key} value={key}>{label}</SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Select value={days} onValueChange={setDays}>
              <SelectTrigger className="h-11 rounded-xl sm:w-36" aria-label="Periodo"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="1">Hoy</SelectItem>
                <SelectItem value="7">7 días</SelectItem>
                <SelectItem value="30">30 días</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </div>

        {error ? <p className="rounded-xl border border-destructive/30 bg-destructive/10 p-4 text-sm text-destructive">{error}</p> : null}

        {!data ? (
          error ? null : <p className="flex justify-center py-10"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></p>
        ) : items.length === 0 ? (
          <p className="py-10 text-center text-sm text-muted-foreground">Sin llamadas con problemas.</p>
        ) : (
          <Card className="overflow-hidden rounded-2xl border-border py-0">
            <ul className="divide-y divide-border">
              {items.map((call) => (
                <li key={call.id}>
                  <button type="button" onClick={() => setSelected(call.id)} className="flex w-full flex-col gap-2 p-4 text-left transition-colors hover:bg-accent sm:flex-row sm:items-center sm:justify-between">
                    <div className="min-w-0">
                      <p className="truncate font-medium">{call.business_name}</p>
                      <p className="text-xs text-muted-foreground tabular-nums">
                        {when(call.start_time)} · {call.phone_number} · {duration(call.duration_seconds)}
                      </p>
                      {call.ai_summary?.startsWith("Sin pedido:") ? <p className="mt-1 truncate text-xs text-muted-foreground">{call.ai_summary}</p> : null}
                    </div>
                    <div className="flex flex-wrap gap-1.5 sm:justify-end">
                      {call.reasons.map((key) => (
                        <span key={key} className="rounded-full border border-warning/25 bg-warning/10 px-2 py-0.5 text-xs text-warning">{data.labels[key] ?? key}</span>
                      ))}
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          </Card>
        )}
      </div>
      <CallDetailSheet callId={selected} onClose={() => setSelected(null)} />
    </AdminLayout>
  )
}
