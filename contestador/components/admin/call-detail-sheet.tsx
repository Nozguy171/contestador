"use client"

import { useEffect, useState } from "react"
import { useRouter } from "next/navigation"
import { ExternalLink, Loader2 } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { enterAdminBusiness, getAdminCall, type AdminCallDetail } from "@/lib/api"

/** Call detail for any business; "Ver en sus registros" opens the business's own logs drawer as the client. */
export function CallDetailSheet({ callId, onClose }: { callId: number | null; onClose: () => void }) {
  const [call, setCall] = useState<AdminCallDetail | null>(null)
  const [opening, setOpening] = useState(false)
  const router = useRouter()

  useEffect(() => {
    setCall(null)
    if (callId === null) return
    getAdminCall(callId).then(setCall).catch((reason) => toast.error(reason instanceof Error ? reason.message : "No se pudo cargar."))
  }, [callId])

  async function openLogs() {
    if (!call) return
    setOpening(true)
    try {
      await enterAdminBusiness(call.business_id)
      router.push("/logs")
    } catch (reason) {
      toast.error(reason instanceof Error ? reason.message : "No se pudo abrir.")
      setOpening(false)
    }
  }

  return (
    <Sheet open={callId !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="w-full gap-0 overflow-y-auto p-0 sm:max-w-xl">
        <SheetHeader className="border-b border-border p-4 pr-14 sm:p-6 sm:pr-16">
          <SheetTitle>{call?.business_name ?? "Llamada"}</SheetTitle>
          <SheetDescription className="tabular-nums">
            {call ? `${new Date(call.start_time).toLocaleString("es-MX", { timeZone: "America/Tijuana" })} · ${call.phone_number}` : ""}
          </SheetDescription>
        </SheetHeader>
        {!call ? (
          <p className="flex justify-center py-10"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></p>
        ) : (
          <div className="space-y-5 p-4 sm:p-6">
            <Button variant="outline" className="h-11 w-full rounded-xl" disabled={opening} onClick={openLogs}>
              {opening ? <Loader2 className="h-4 w-4 animate-spin" /> : <ExternalLink className="h-4 w-4" />}
              Ver en sus registros
            </Button>
            <dl className="grid grid-cols-2 gap-3 text-sm">
              <div><dt className="text-xs text-muted-foreground">Estado</dt><dd className="font-medium">{call.status}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Duración</dt><dd className="font-medium tabular-nums">{call.duration_seconds ?? 0} s</dd></div>
              <div><dt className="text-xs text-muted-foreground">Pedido</dt><dd className="font-medium">{call.resulted_in_order ? "Sí" : "No"}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Transferida</dt><dd className="font-medium">{call.transfer_requested ? "Sí" : "No"}</dd></div>
            </dl>
            {call.flags.length ? (
              <div className="flex flex-wrap gap-1.5">
                {call.flags.map((flag) => (
                  <span key={flag} className="rounded-full border border-destructive/25 bg-destructive/10 px-2 py-0.5 font-mono text-xs text-destructive">{flag}</span>
                ))}
              </div>
            ) : null}
            {call.ai_summary ? <p className="rounded-xl bg-muted/60 p-3 text-sm">{call.ai_summary}</p> : null}
            <section>
              <h3 className="mb-2 text-sm font-medium">Conversación</h3>
              <pre className="max-h-96 overflow-y-auto whitespace-pre-wrap rounded-xl border border-border p-3 text-sm leading-relaxed">{call.transcript || "Sin transcripción."}</pre>
            </section>
            {call.tool_calls.length ? (
              <section>
                <h3 className="mb-2 text-sm font-medium">Herramientas</h3>
                <ul className="space-y-2">
                  {call.tool_calls.map((tool, index) => (
                    <li key={index}>
                      <details className="rounded-xl border border-border p-3 text-xs">
                        <summary className="cursor-pointer font-mono">{tool.tool_name}</summary>
                        <pre className="mt-2 overflow-x-auto whitespace-pre-wrap">{JSON.stringify(tool.payload, null, 2)}</pre>
                      </details>
                    </li>
                  ))}
                </ul>
              </section>
            ) : null}
          </div>
        )}
      </SheetContent>
    </Sheet>
  )
}
