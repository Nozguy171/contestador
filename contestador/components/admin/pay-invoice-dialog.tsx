"use client"

import { FormEvent, useEffect, useState } from "react"
import { Loader2 } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { payAdminInvoice, type Invoice } from "@/lib/api"
import { monthLabel, mxn } from "./admin-layout"

export function PayInvoiceDialog({ invoice, onClose, onPaid }: { invoice: Invoice | null; onClose: () => void; onPaid: () => void }) {
  const [method, setMethod] = useState("Transferencia")
  const [reference, setReference] = useState("")
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    setMethod("Transferencia")
    setReference("")
  }, [invoice])

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (!invoice) return
    setSaving(true)
    try {
      await payAdminInvoice(invoice.id, { method: method.trim(), reference: reference.trim() })
      toast.success("Pago registrado")
      onPaid()
    } catch (reason) {
      toast.error(reason instanceof Error ? reason.message : "No se pudo registrar el pago.")
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog open={Boolean(invoice)} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="rounded-2xl sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Marcar pagado</DialogTitle>
          {invoice ? (
            <p className="text-sm text-muted-foreground first-letter:uppercase tabular-nums">{monthLabel(invoice.month)} · {mxn.format(invoice.total_mxn)}</p>
          ) : null}
        </DialogHeader>
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="pay-method">Método</Label>
            <Input id="pay-method" className="h-11 rounded-xl" value={method} onChange={(event) => setMethod(event.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="pay-reference">Referencia</Label>
            <Input id="pay-reference" className="h-11 rounded-xl" autoComplete="off" value={reference} onChange={(event) => setReference(event.target.value)} />
          </div>
          <DialogFooter className="gap-2">
            <Button type="button" variant="outline" className="h-11 rounded-xl" onClick={onClose}>Cancelar</Button>
            <Button type="submit" className="h-11 rounded-xl" disabled={saving}>
              {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
              Registrar pago
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
