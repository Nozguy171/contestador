"use client"

import { useEffect, useState } from "react"
import { useParams } from "next/navigation"
import { CheckCircle2, MapPin, Navigation, Phone } from "lucide-react"
import { Button } from "@/components/ui/button"
import { getDriverView, markDriverDelivered, type DriverView } from "@/lib/api"

function money(amount: string | number | null) {
  return new Intl.NumberFormat("es-MX", { style: "currency", currency: "MXN" }).format(Number(amount ?? 0))
}

const paymentLabel = { cash: "Efectivo", card: "Tarjeta", online: "Ya pagado en línea" } as const

export default function DriverPage() {
  const { token } = useParams<{ token: string }>()
  const [order, setOrder] = useState<DriverView | null>(null)
  const [error, setError] = useState("")
  const [isSaving, setIsSaving] = useState(false)

  useEffect(() => {
    getDriverView(token).then(setOrder).catch((reason) => setError(reason instanceof Error ? reason.message : "Esta liga ya no es válida."))
  }, [token])

  async function delivered() {
    if (!window.confirm("¿Ya entregaste el pedido?")) return
    try {
      setIsSaving(true)
      setOrder(await markDriverDelivered(token))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo marcar como entregado.")
    } finally {
      setIsSaving(false)
    }
  }

  if (error && !order) return <main className="mx-auto max-w-md p-6 text-center text-sm text-muted-foreground">{error}</main>
  if (!order) return <main className="mx-auto max-w-md p-6 text-center text-sm text-muted-foreground">Cargando...</main>

  const address = order.delivery_address ?? ""
  const query = encodeURIComponent(address)
  const isDelivered = order.status === "delivered"
  const collect = order.payment_method === "cash" || order.payment_method === "card"

  return (
    <main className="mx-auto min-h-screen max-w-md space-y-4 bg-background p-4 pb-28">
      <header>
        <p className="text-xs text-muted-foreground">{order.business_name}</p>
        <h1 className="text-xl font-semibold">{order.folio}</h1>
        <p className="text-sm">{order.customer_name}</p>
      </header>

      <section className="space-y-3 rounded-2xl border border-border p-4">
        <p className="flex gap-2 text-base font-medium"><MapPin className="mt-0.5 h-5 w-5 shrink-0" />{address || "Sin dirección"}</p>
        {order.delivery_references ? <p className="text-sm text-muted-foreground">Referencias: {order.delivery_references}</p> : null}
        {address ? (
          <div className="grid grid-cols-2 gap-2">
            <Button asChild variant="outline" className="h-12 rounded-xl"><a href={`https://www.google.com/maps/dir/?api=1&destination=${query}`} target="_blank" rel="noopener"><Navigation className="mr-2 h-4 w-4" />Maps</a></Button>
            <Button asChild variant="outline" className="h-12 rounded-xl"><a href={`https://waze.com/ul?q=${query}&navigate=yes`} target="_blank" rel="noopener"><Navigation className="mr-2 h-4 w-4" />Waze</a></Button>
          </div>
        ) : null}
        <Button asChild variant="outline" className="h-12 w-full rounded-xl"><a href={`tel:${order.phone_number}`}><Phone className="mr-2 h-4 w-4" />Llamar al cliente</a></Button>
      </section>

      <section className="space-y-1 rounded-2xl border border-border p-4">
        <p className="text-sm text-muted-foreground">{collect ? "Cobrar" : "Total"}</p>
        <p className="text-3xl font-semibold">{money(order.total)}</p>
        <p className="text-sm">{paymentLabel[order.payment_method]}</p>
        {Number(order.change_due) > 0 ? (
          <p className="pt-2 text-base font-semibold text-warning">Paga con {money(order.cash_change_for)} · lleva {money(order.change_due)} de cambio</p>
        ) : null}
      </section>

      <section className="space-y-1 rounded-2xl border border-border p-4 text-sm">
        {order.items.map((item, index) => (
          <p key={index}>{item.quantity} × {item.name}{item.modifiers.length ? ` (${item.modifiers.join(", ")})` : ""}</p>
        ))}
        {order.notes ? <p className="pt-2 font-medium">Nota: {order.notes}</p> : null}
      </section>

      {error ? <p className="text-sm text-destructive">{error}</p> : null}

      <div className="fixed inset-x-0 bottom-0 border-t border-border bg-background p-4">
        <div className="mx-auto max-w-md">
          {isDelivered ? (
            <p className="flex h-14 items-center justify-center gap-2 font-semibold text-success"><CheckCircle2 className="h-5 w-5" />Entregado</p>
          ) : (
            <Button className="h-14 w-full rounded-xl text-base" disabled={isSaving} onClick={() => void delivered()}>
              {isSaving ? "Guardando..." : "Entregado"}
            </Button>
          )}
        </div>
      </div>
    </main>
  )
}
