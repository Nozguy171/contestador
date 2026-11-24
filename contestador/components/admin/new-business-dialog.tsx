"use client"

import { FormEvent, useEffect, useState } from "react"
import { Loader2, Plus } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { createAdminBusiness, getAdminSettings } from "@/lib/api"
import { SetupLinkDialog, type SetupLink } from "./setup-link-dialog"

const EMPTY = { business_name: "", owner_name: "", owner_email: "", twilio_phone_number: "", base_mxn: "", markup: "" }

function optionalNumber(value: string) {
  return value.trim() === "" ? null : Number(value)
}

export function NewBusinessDialog({ onCreated }: { onCreated: () => void }) {
  const [open, setOpen] = useState(false)
  const [form, setForm] = useState(EMPTY)
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)
  const [link, setLink] = useState<SetupLink | null>(null)
  const [defaults, setDefaults] = useState<{ base: string; markup: string } | null>(null)

  useEffect(() => {
    getAdminSettings()
      .then((settings) => setDefaults({ base: String(settings.base_mxn), markup: String(settings.markup) }))
      .catch(() => undefined)
  }, [])

  // The price starts filled with the global default; only a changed value becomes a custom price.
  useEffect(() => {
    if (open && defaults) setForm((current) => ({ ...current, base_mxn: current.base_mxn || defaults.base, markup: current.markup || defaults.markup }))
  }, [open, defaults])

  function field(key: keyof typeof EMPTY) {
    return { value: form[key], onChange: (event: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [key]: event.target.value }) }
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setError("")
    if (!form.business_name.trim() || !form.owner_name.trim() || !form.owner_email.trim()) {
      setError("Completa nombre del negocio, dueño y correo.")
      return
    }
    const base = form.base_mxn === defaults?.base ? null : optionalNumber(form.base_mxn)
    const markup = form.markup === defaults?.markup ? null : optionalNumber(form.markup)
    if ((base !== null && (!Number.isFinite(base) || base < 0)) || (markup !== null && (!Number.isFinite(markup) || markup <= 0))) {
      setError("Revisa el precio.")
      return
    }
    setSaving(true)
    try {
      const result = await createAdminBusiness({
        business_name: form.business_name.trim(),
        owner_name: form.owner_name.trim(),
        owner_email: form.owner_email.trim(),
        twilio_phone_number: form.twilio_phone_number.trim() || undefined,
        base_mxn: base,
        markup,
      })
      setOpen(false)
      setForm(EMPTY)
      setLink({ title: result.business.name, name: form.owner_name.trim(), email: result.user.email, url: result.setup_url })
      onCreated()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo crear el negocio.")
    } finally {
      setSaving(false)
    }
  }

  return (
    <>
      <Button className="h-11 rounded-xl" onClick={() => setOpen(true)}>
        <Plus className="h-4 w-4" />
        Nuevo negocio
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-h-[90vh] overflow-y-auto rounded-2xl sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Nuevo negocio</DialogTitle>
          </DialogHeader>
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="nb-name">Nombre del negocio</Label>
              <Input id="nb-name" className="h-11 rounded-xl" required {...field("business_name")} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="nb-owner">Nombre del dueño</Label>
              <Input id="nb-owner" className="h-11 rounded-xl" autoComplete="off" required {...field("owner_name")} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="nb-email">Correo del dueño</Label>
              <Input id="nb-email" type="email" className="h-11 rounded-xl" autoComplete="off" required {...field("owner_email")} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="nb-phone">Número Twilio (opcional)</Label>
              <Input id="nb-phone" type="tel" inputMode="tel" placeholder="+52…" className="h-11 rounded-xl" {...field("twilio_phone_number")} />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <Label htmlFor="nb-base">Base mensual</Label>
                <Input id="nb-base" type="number" inputMode="decimal" min={0} step="any" className="h-11 rounded-xl tabular-nums" {...field("base_mxn")} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="nb-markup">Multiplicador</Label>
                <Input id="nb-markup" type="number" inputMode="decimal" min={0} step="any" className="h-11 rounded-xl tabular-nums" {...field("markup")} />
              </div>
            </div>
            {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
            <DialogFooter className="gap-2">
              <Button type="button" variant="outline" className="h-11 rounded-xl" onClick={() => setOpen(false)}>Cancelar</Button>
              <Button type="submit" className="h-11 rounded-xl" disabled={saving}>
                {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
                Crear
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
      <SetupLinkDialog link={link} onClose={() => setLink(null)} />
    </>
  )
}
