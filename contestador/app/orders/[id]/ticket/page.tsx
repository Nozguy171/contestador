"use client"

import { useEffect, useState } from "react"
import { useParams } from "next/navigation"
import { Printer } from "lucide-react"
import { Button } from "@/components/ui/button"
import { getOrder, getStoredCurrentBusiness } from "@/lib/api"
import { orderSourceLabel } from "@/lib/order-status"
import type { Order } from "@/lib/types"

const WIDTH_KEY = "contestador_ticket_width"

function money(amount: number) {
  return new Intl.NumberFormat("es-MX", { style: "currency", currency: "MXN" }).format(amount)
}

const paymentLabel = { cash: "Efectivo", card: "Tarjeta", online: "Pago en línea" } as const

export default function TicketPage() {
  const params = useParams<{ id: string }>()
  const [order, setOrder] = useState<Order | null>(null)
  const [error, setError] = useState("")
  const [width, setWidth] = useState<58 | 80>(80)
  const [businessName, setBusinessName] = useState("")

  useEffect(() => {
    try {
      if (localStorage.getItem(WIDTH_KEY) === "58") setWidth(58)
    } catch {
      // Sin almacenamiento se queda en 80 mm.
    }
    setBusinessName(getStoredCurrentBusiness()?.name ?? "")
    getOrder(params.id).then(setOrder).catch((reason) => setError(reason instanceof Error ? reason.message : "No se pudo cargar el pedido."))
  }, [params.id])

  function changeWidth(next: 58 | 80) {
    setWidth(next)
    try {
      localStorage.setItem(WIDTH_KEY, String(next))
    } catch {
      // Sin almacenamiento solo se pierde la preferencia.
    }
  }

  if (error) return <p className="p-6 text-sm text-destructive">{error}</p>
  if (!order) return <p className="p-6 text-sm text-muted-foreground">Cargando...</p>

  const created = new Date(order.createdAt).toLocaleString("es-MX", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })
  const changeDue = order.paymentMethod === "cash" && order.cashChangeFor && order.cashChangeFor > order.total ? order.cashChangeFor - order.total : 0
  const items = order.items.map((item) => (
    <div key={item.id} className="ticket-line">
      <p className="ticket-strong">{item.quantity} × {item.name}</p>
      {item.modifiers?.map((modifier) => <p key={modifier} className="ticket-indent">+ {modifier}</p>)}
      {item.notes ? <p className="ticket-indent ticket-strong">» {item.notes}</p> : null}
    </div>
  ))

  return (
    <div className="min-h-screen bg-muted/40 py-6 print:bg-white print:p-0">
      <style>{`
        .ticket { width: ${width}mm; padding: 3mm; background: white; color: black; font-family: ui-monospace, Menlo, monospace; font-size: ${width === 58 ? 11 : 13}px; line-height: 1.35; }
        .ticket p { margin: 0; overflow-wrap: anywhere; }
        .ticket hr { border: 0; border-top: 1px dashed black; margin: 2mm 0; }
        .ticket-strong { font-weight: 700; }
        .ticket-big { font-size: 1.35em; font-weight: 700; }
        .ticket-indent { padding-left: 3mm; }
        .ticket-line { margin-bottom: 1.5mm; }
        .ticket-row { display: flex; justify-content: space-between; gap: 2mm; }
        .ticket-center { text-align: center; }
        @media print {
          @page { size: ${width}mm auto; margin: 0; }
          body { background: white !important; }
          .ticket { padding: 2mm; }
          .ticket + .ticket { break-before: page; }
        }
      `}</style>

      <div className="mx-auto mb-4 flex max-w-md flex-wrap items-center justify-center gap-2 px-4 print:hidden">
        <div className="flex rounded-xl border border-border bg-background p-1">
          {([58, 80] as const).map((option) => (
            <Button key={option} size="sm" variant={width === option ? "default" : "ghost"} className="rounded-lg" onClick={() => changeWidth(option)}>
              {option} mm
            </Button>
          ))}
        </div>
        <Button className="rounded-xl" onClick={() => window.print()}>
          <Printer className="mr-2 h-4 w-4" />Imprimir
        </Button>
      </div>

      <div className="flex flex-col items-center gap-4 print:block">
        <section className="ticket shadow print:shadow-none">
          <p className="ticket-center ticket-strong">COCINA</p>
          <p className="ticket-center ticket-big">{order.folio}</p>
          <p className="ticket-center">{created} · {orderSourceLabel(order.source)}</p>
          <p className="ticket-center ticket-strong">{order.type === "delivery" ? "A DOMICILIO" : "PARA RECOGER"}</p>
          <p className="ticket-center">{order.customerName}</p>
          <hr />
          {items}
          {order.notes ? (<><hr /><p className="ticket-strong">NOTA: {order.notes}</p></>) : null}
        </section>

        <section className="ticket shadow print:shadow-none">
          {businessName ? <p className="ticket-center ticket-strong">{businessName}</p> : null}
          <p className="ticket-center ticket-big">{order.folio}</p>
          <p className="ticket-center">{created}</p>
          <hr />
          <p className="ticket-strong">{order.customerName}</p>
          <p>Tel. {order.phoneNumber}</p>
          {order.type === "delivery" ? (
            <>
              {order.deliveryAddress ? <p className="ticket-strong">{order.deliveryAddress}</p> : null}
              {order.deliveryReferences ? <p>Ref: {order.deliveryReferences}</p> : null}
              {order.driverName ? <p>Repartidor: {order.driverName}</p> : null}
            </>
          ) : <p className="ticket-strong">Recoge en sucursal</p>}
          <hr />
          {order.items.map((item) => (
            <div key={item.id} className="ticket-line">
              <div className="ticket-row"><span>{item.quantity} × {item.name}</span><span>{money(item.lineTotal ?? item.price * item.quantity)}</span></div>
              {item.modifiers?.map((modifier) => <p key={modifier} className="ticket-indent">+ {modifier}</p>)}
              {item.notes ? <p className="ticket-indent">» {item.notes}</p> : null}
            </div>
          ))}
          <hr />
          <div className="ticket-row"><span>Subtotal</span><span>{money(order.subtotal)}</span></div>
          {order.discount > 0 ? <div className="ticket-row"><span>Descuento</span><span>-{money(order.discount)}</span></div> : null}
          {order.deliveryFee > 0 ? <div className="ticket-row"><span>Envío</span><span>{money(order.deliveryFee)}</span></div> : null}
          <div className="ticket-row ticket-big"><span>TOTAL</span><span>{money(order.total)}</span></div>
          <p>Pago: {paymentLabel[order.paymentMethod]}</p>
          {changeDue > 0 ? (
            <>
              <p>Paga con: {money(order.cashChangeFor ?? 0)}</p>
              <p className="ticket-strong">Llevar cambio: {money(changeDue)}</p>
            </>
          ) : null}
          {order.notes ? (<><hr /><p>Nota: {order.notes}</p></>) : null}
        </section>
      </div>
    </div>
  )
}
