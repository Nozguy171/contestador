"use client"

import { useEffect, useState } from "react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { getDriverLink, sendOrderWithDriver } from "@/lib/api"
import type { Order } from "@/lib/types"

/** Copia la liga del repartidor. La liga deja de servir si se cambia el repartidor. */
export async function copyDriverLink(orderId: string) {
  try {
    const url = await getDriverLink(orderId)
    try {
      await navigator.clipboard.writeText(url)
      toast.success("Liga copiada")
    } catch {
      window.prompt("Copia la liga del repartidor", url)
    }
  } catch (error) {
    toast.error(error instanceof Error ? error.message : "No se pudo crear la liga.")
  }
}

interface DriverDialogProps {
  order: Order | null
  onOpenChange: (open: boolean) => void
  onSent: (order: Order) => void
}

/** Pide el repartidor antes de pasar el pedido a "en reparto". */
export function DriverDialog({ order, onOpenChange, onSent }: DriverDialogProps) {
  const [name, setName] = useState("")
  const [phone, setPhone] = useState("")
  const [isSaving, setIsSaving] = useState(false)

  useEffect(() => {
    if (order) {
      setName(order.driverName ?? "")
      setPhone(order.driverPhone ?? "")
    }
  }, [order])

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    if (!order || !name.trim()) return
    try {
      setIsSaving(true)
      const updated = await sendOrderWithDriver(order.id, { name: name.trim(), phone: phone.trim() || undefined })
      toast.success(`${updated.folio}: en reparto con ${updated.driverName}`)
      onSent(updated)
      onOpenChange(false)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "No se pudo enviar a reparto.")
    } finally {
      setIsSaving(false)
    }
  }

  return (
    <Dialog open={Boolean(order)} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-sm">
        <form onSubmit={submit} className="space-y-4">
          <DialogHeader>
            <DialogTitle>¿Quién lo lleva?</DialogTitle>
            <DialogDescription>{order?.folio}</DialogDescription>
          </DialogHeader>
          <div className="space-y-2">
            <Label htmlFor="driver-name">Repartidor</Label>
            <Input id="driver-name" value={name} onChange={(event) => setName(event.target.value)} autoComplete="off" required autoFocus />
          </div>
          <div className="space-y-2">
            <Label htmlFor="driver-phone">Teléfono (opcional)</Label>
            <Input id="driver-phone" type="tel" inputMode="tel" value={phone} onChange={(event) => setPhone(event.target.value)} autoComplete="off" />
          </div>
          <DialogFooter>
            <Button type="submit" className="w-full rounded-xl" disabled={isSaving || !name.trim()}>
              {isSaving ? "Enviando..." : "Enviar a reparto"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
