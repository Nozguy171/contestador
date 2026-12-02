"use client"

import { useEffect, useState } from "react"
import { Check, Circle, Loader2, Search } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import { Switch } from "@/components/ui/switch"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog"
import {
  applyAdminMenuImport,
  applyAdminTemplate,
  previewAdminMenuImport,
  getAdminAdvancedBot,
  listAdminCatalogLocalities,
  saveAdminAdvancedBot,
  type AddressCatalogVersion,
  type AddressLocality,
  type AdminAdvancedBot,
  assignAdminNumber,
  buyAdminTwilioNumber,
  getAdminPrompt,
  listAdminTemplates,
  moveAdminDemoNumber,
  releaseAdminTwilioNumber,
  searchAdminTwilioNumbers,
  updateAdminPrompt,
  type AdminBusinessDetail,
  type AdminSettings,
  type Invoice,
} from "@/lib/api"
import { cn } from "@/lib/utils"
import { monthLabel, mxn } from "./admin-layout"
import { PayInvoiceDialog } from "./pay-invoice-dialog"
import { MenuImportDialog } from "@/components/menu/menu-import-dialog"

function errorMessage(reason: unknown) {
  return reason instanceof Error ? reason.message : "No se pudo completar la operación."
}

export function OpsSection({ title, children, className }: { title: string; children: React.ReactNode; className?: string }) {
  return (
    <Card className={cn("rounded-2xl border-border", className)}>
      <CardContent className="p-5 sm:p-6">
        <h2 className="mb-4 text-sm font-medium">{title}</h2>
        {children}
      </CardContent>
    </Card>
  )
}

export function ReadinessSection({ items }: { items: AdminBusinessDetail["readiness"] }) {
  const done = items.filter((item) => item.ok).length
  return (
    <OpsSection title={`Listo para recibir llamadas · ${done}/${items.length}`}>
      <ul className="grid gap-2 sm:grid-cols-2">
        {items.map((item) => (
          <li key={item.key} className="flex items-center gap-2 text-sm">
            {item.ok ? <Check className="h-4 w-4 text-success" /> : <Circle className="h-4 w-4 text-muted-foreground" />}
            <span className={item.ok ? "" : "text-muted-foreground"}>{item.label}</span>
          </li>
        ))}
      </ul>
    </OpsSection>
  )
}

export function InvoicesSection({ invoices, onChanged }: { invoices: Invoice[]; onChanged: () => void }) {
  const [paying, setPaying] = useState<Invoice | null>(null)
  return (
    <OpsSection title="Estado de cuenta">
      {invoices.length === 0 ? (
        <p className="text-sm text-muted-foreground">Sin meses cerrados.</p>
      ) : (
        <ul className="divide-y divide-border">
          {invoices.map((invoice) => (
            <li key={invoice.id} className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <p className="text-sm font-medium first-letter:uppercase">{monthLabel(invoice.month)} · <span className="tabular-nums">{mxn.format(invoice.total_mxn)}</span></p>
                <p className="text-xs text-muted-foreground tabular-nums">
                  {invoice.status === "paid"
                    ? `Pagado${invoice.payment_method ? ` · ${invoice.payment_method}` : ""}${invoice.payment_reference ? ` · ${invoice.payment_reference}` : ""}`
                    : invoice.days_overdue
                      ? `${invoice.days_overdue} días de atraso`
                      : "Pendiente"}
                </p>
              </div>
              {invoice.status === "pending" ? (
                <Button variant="outline" className="h-11 rounded-xl" onClick={() => setPaying(invoice)}>Marcar pagado</Button>
              ) : null}
            </li>
          ))}
        </ul>
      )}
      <PayInvoiceDialog invoice={paying} onClose={() => setPaying(null)} onPaid={() => { setPaying(null); onChanged() }} />
    </OpsSection>
  )
}

type Confirm = { title: string; description: string; action: () => Promise<void> } | null

export function NumberSection({ business, settings, onChanged }: { business: AdminBusinessDetail; settings: AdminSettings | null; onChanged: () => void }) {
  const [manual, setManual] = useState("")
  const [areaCode, setAreaCode] = useState("686")
  const [country, setCountry] = useState("MX")
  const [results, setResults] = useState<Array<{ phone_number: string; locality: string | null }> | null>(null)
  const [busy, setBusy] = useState(false)
  const [confirm, setConfirm] = useState<Confirm>(null)

  async function run(action: () => Promise<unknown>, done: string) {
    setBusy(true)
    try {
      await action()
      toast.success(done)
      setConfirm(null)
      setResults(null)
      onChanged()
    } catch (reason) {
      toast.error(errorMessage(reason))
    } finally {
      setBusy(false)
    }
  }

  async function search() {
    setBusy(true)
    try {
      setResults(await searchAdminTwilioNumbers(country, areaCode))
    } catch (reason) {
      toast.error(errorMessage(reason))
    } finally {
      setBusy(false)
    }
  }

  const number = business.twilio_phone_number
  const isDemo = Boolean(settings?.demo_number && number === settings.demo_number)

  return (
    <OpsSection title="Número">
      <div className="space-y-4">
        <p className="text-lg font-semibold tabular-nums">{number ?? "Sin número"}{isDemo ? <span className="ml-2 text-xs font-normal text-muted-foreground">Demo</span> : null}</p>

        {number ? (
          <Button
            variant="outline"
            className="h-11 rounded-xl text-destructive hover:text-destructive"
            disabled={busy}
            onClick={() =>
              setConfirm({
                title: isDemo ? `¿Quitar el número demo de ${business.name}?` : `¿Dar de baja ${number}?`,
                description: isDemo ? "El número demo queda libre." : "Se libera en Twilio y deja de recibir llamadas.",
                action: () => run(() => releaseAdminTwilioNumber(business.id), "Número dado de baja"),
              })
            }
          >
            {isDemo ? "Quitar número demo" : "Dar de baja el número"}
          </Button>
        ) : (
          <>
            {settings?.demo_number ? (
              <Button variant="outline" className="h-11 w-full rounded-xl sm:w-auto" disabled={busy} onClick={() => run(() => moveAdminDemoNumber(business.id), "Número demo asignado")}>
                Usar número demo aquí
              </Button>
            ) : null}

            <div className="space-y-1.5">
              <Label htmlFor="manual-number">Asignar número existente</Label>
              <div className="flex gap-2">
                <Input id="manual-number" type="tel" placeholder="+52…" className="h-11 rounded-xl" value={manual} onChange={(event) => setManual(event.target.value)} />
                <Button className="h-11 rounded-xl" disabled={busy || !manual.trim()} onClick={() => run(() => assignAdminNumber(business.id, manual.trim()), "Número asignado")}>Asignar</Button>
              </div>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="area-code">Comprar en Twilio</Label>
              <div className="flex gap-2">
                <Select value={country} onValueChange={setCountry}>
                  <SelectTrigger className="h-11 w-20 rounded-xl" aria-label="País"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="MX">MX</SelectItem>
                    <SelectItem value="US">US</SelectItem>
                  </SelectContent>
                </Select>
                <Input id="area-code" inputMode="numeric" placeholder="Lada" className="h-11 rounded-xl tabular-nums" value={areaCode} onChange={(event) => setAreaCode(event.target.value)} />
                <Button variant="outline" className="h-11 rounded-xl" disabled={busy} onClick={search}>
                  {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />}
                  Buscar
                </Button>
              </div>
            </div>
            {results ? (
              results.length === 0 ? (
                <p className="text-sm text-muted-foreground">Sin números disponibles.</p>
              ) : (
                <ul className="divide-y divide-border">
                  {results.map((item) => (
                    <li key={item.phone_number} className="flex items-center justify-between gap-3 py-2">
                      <span className="text-sm tabular-nums">{item.phone_number}<span className="ml-2 text-xs text-muted-foreground">{item.locality}</span></span>
                      <Button
                        variant="outline"
                        className="h-11 rounded-xl"
                        disabled={busy}
                        onClick={() =>
                          setConfirm({
                            title: `¿Comprar ${item.phone_number}?`,
                            description: `Twilio cobra la renta cada mes (aprox. ${settings ? `${settings.number_monthly_usd} USD` : "—"}). Queda conectado a ${business.name}.`,
                            action: () => run(() => buyAdminTwilioNumber(business.id, item.phone_number), "Número comprado"),
                          })
                        }
                      >
                        Comprar
                      </Button>
                    </li>
                  ))}
                </ul>
              )
            ) : null}
          </>
        )}
      </div>
      <AlertDialog open={Boolean(confirm)} onOpenChange={(open) => !open && setConfirm(null)}>
        <AlertDialogContent className="rounded-2xl">
          <AlertDialogHeader>
            <AlertDialogTitle>{confirm?.title}</AlertDialogTitle>
            <AlertDialogDescription>{confirm?.description}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel className="h-11 rounded-xl">Cancelar</AlertDialogCancel>
            <AlertDialogAction
              className="h-11 rounded-xl"
              disabled={busy}
              onClick={(event) => {
                event.preventDefault()
                void confirm?.action()
              }}
            >
              {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
              Confirmar
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </OpsSection>
  )
}

export function MenuSetupSection({ business, onChanged }: { business: AdminBusinessDetail; onChanged: () => void }) {
  const [templates, setTemplates] = useState<Array<{ key: string; label: string }>>([])
  const [template, setTemplate] = useState("")
  const [busy, setBusy] = useState(false)
  const [importing, setImporting] = useState(false)
  const hasProducts = business.readiness.find((item) => item.key === "products")?.ok ?? false

  useEffect(() => {
    listAdminTemplates().then(setTemplates).catch(() => undefined)
  }, [])

  async function applyTemplate() {
    setBusy(true)
    try {
      await applyAdminTemplate(business.id, template)
      toast.success("Plantilla aplicada")
      onChanged()
    } catch (reason) {
      toast.error(errorMessage(reason))
    } finally {
      setBusy(false)
    }
  }

  return (
    <OpsSection title="Menú y contenido">
      <div className="space-y-4">
        {!hasProducts ? (
          <div className="space-y-1.5">
            <Label htmlFor="template">Plantilla por giro</Label>
            <div className="flex gap-2">
              <Select value={template} onValueChange={setTemplate}>
                <SelectTrigger id="template" className="h-11 flex-1 rounded-xl"><SelectValue placeholder="Elige giro" /></SelectTrigger>
                <SelectContent>
                  {templates.map((item) => (
                    <SelectItem key={item.key} value={item.key}>{item.label}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Button className="h-11 rounded-xl" disabled={busy || !template} onClick={applyTemplate}>
                {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
                Aplicar
              </Button>
            </div>
          </div>
        ) : null}
        <Button variant="outline" className="h-11 w-full rounded-xl sm:w-auto" onClick={() => setImporting(true)}>
          Importar menú desde foto o PDF
        </Button>
      </div>
      <MenuImportDialog
        open={importing}
        onClose={() => setImporting(false)}
        onCreated={() => { setImporting(false); onChanged() }}
        preview={(files) => previewAdminMenuImport(business.id, files)}
        apply={(menu) => applyAdminMenuImport(business.id, menu)}
      />
    </OpsSection>
  )
}

export function PromptSection({ businessId }: { businessId: number }) {
  const [prompt, setPrompt] = useState<string | null>(null)
  const [instructions, setInstructions] = useState("")
  const [saving, setSaving] = useState(false)
  const [showPrompt, setShowPrompt] = useState(false)

  useEffect(() => {
    getAdminPrompt(businessId)
      .then((data) => {
        setPrompt(data.prompt)
        setInstructions(data.special_instructions ?? "")
      })
      .catch((reason) => toast.error(errorMessage(reason)))
  }, [businessId])

  async function save() {
    setSaving(true)
    try {
      const data = await updateAdminPrompt(businessId, instructions)
      setPrompt(data.prompt)
      toast.success("Instrucciones guardadas")
    } catch (reason) {
      toast.error(errorMessage(reason))
    } finally {
      setSaving(false)
    }
  }

  return (
    <OpsSection title="Bot">
      <div className="space-y-4">
        <div className="space-y-1.5">
          <Label htmlFor="special-instructions">Instrucciones del negocio</Label>
          <Textarea id="special-instructions" rows={4} className="rounded-xl" value={instructions} onChange={(event) => setInstructions(event.target.value)} />
        </div>
        <div className="flex flex-col gap-2 sm:flex-row">
          <Button className="h-11 rounded-xl" disabled={saving || prompt === null} onClick={save}>
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            Guardar
          </Button>
          <Button variant="outline" className="h-11 rounded-xl" disabled={prompt === null} onClick={() => setShowPrompt((value) => !value)}>
            {showPrompt ? "Ocultar prompt" : "Ver prompt real"}
          </Button>
        </div>
        {showPrompt && prompt ? (
          <pre className="max-h-[28rem] overflow-y-auto whitespace-pre-wrap rounded-xl border border-border bg-muted/40 p-3 text-xs leading-relaxed">{prompt}</pre>
        ) : null}
      </div>
    </OpsSection>
  )
}

export function MenuGapsSection({ gaps }: { gaps: AdminBusinessDetail["menu_gaps"] }) {
  if (!gaps.missing.length && !gaps.errors.length) return null
  return (
    <OpsSection title="Lo que piden y no está · 30 días">
      <div className="space-y-4">
        {gaps.missing.length ? (
          <ul className="flex flex-wrap gap-2">
            {gaps.missing.map((item) => (
              <li key={item.text} className="rounded-full bg-muted px-3 py-1 text-sm">
                {item.text} <span className="text-muted-foreground tabular-nums">×{item.count}</span>
              </li>
            ))}
          </ul>
        ) : null}
        {gaps.errors.length ? (
          <ul className="divide-y divide-border text-sm">
            {gaps.errors.map((item) => (
              <li key={`${item.tool}-${item.message}`} className="flex items-start justify-between gap-3 py-2">
                <span className="min-w-0"><span className="font-mono text-xs text-muted-foreground">{item.tool}</span> {item.message}</span>
                <span className="shrink-0 tabular-nums text-muted-foreground">×{item.count}</span>
              </li>
            ))}
          </ul>
        ) : null}
      </div>
    </OpsSection>
  )
}

const ADDRESS_MODES: Array<{ value: AdminAdvancedBot["voice_address_mode"]; label: string }> = [
  { value: "off", label: "Apagado" },
  { value: "shadow", label: "Solo registrar" },
  { value: "candidate", label: "Sugerir colonia" },
  { value: "enforce", label: "Exigir zona de entrega" },
]

export function AdvancedBotSection({ businessId }: { businessId: number }) {
  const [values, setValues] = useState<AdminAdvancedBot | null>(null)
  const [catalogs, setCatalogs] = useState<AddressCatalogVersion[]>([])
  const [localities, setLocalities] = useState<AddressLocality[]>([])
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    getAdminAdvancedBot(businessId)
      .then((data) => {
        setValues(data.values)
        setCatalogs(data.catalogs)
      })
      .catch((reason) => toast.error(errorMessage(reason)))
  }, [businessId])

  const versionId = values?.geo_catalog_version_id ?? null
  useEffect(() => {
    if (!versionId) {
      setLocalities([])
      return
    }
    listAdminCatalogLocalities(businessId, versionId).then(setLocalities).catch(() => setLocalities([]))
  }, [businessId, versionId])

  async function save() {
    if (!values) return
    setSaving(true)
    try {
      await saveAdminAdvancedBot(businessId, values)
      toast.success("Ajustes guardados")
    } catch (reason) {
      toast.error(errorMessage(reason))
    } finally {
      setSaving(false)
    }
  }

  return (
    <OpsSection title="Ajustes avanzados del bot">
      {!values ? (
        <p className="flex justify-center py-4"><Loader2 className="h-4 w-4 animate-spin text-muted-foreground" /></p>
      ) : (
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="adv-catalog">Catálogo geográfico</Label>
              <Select
                value={values.geo_catalog_version_id ? String(values.geo_catalog_version_id) : "none"}
                onValueChange={(value) => setValues({ ...values, geo_catalog_version_id: value === "none" ? null : Number(value), locality_code: null })}
              >
                <SelectTrigger id="adv-catalog" className="h-11 w-full rounded-xl"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="none">Sin catálogo</SelectItem>
                  {catalogs.map((catalog) => (
                    <SelectItem key={catalog.id} value={String(catalog.id)}>
                      {catalog.entity_name ?? catalog.entity_code} · {catalog.municipality_name ?? catalog.municipality_code} · {catalog.edition}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="adv-locality">Localidad</Label>
              <Select
                value={values.locality_code ?? ""}
                disabled={!values.geo_catalog_version_id || localities.length === 0}
                onValueChange={(value) => setValues({ ...values, locality_code: value })}
              >
                <SelectTrigger id="adv-locality" className="h-11 w-full rounded-xl"><SelectValue placeholder="Elige localidad" /></SelectTrigger>
                <SelectContent>
                  {localities.map((locality) => (
                    <SelectItem key={locality.code} value={locality.code}>{locality.name}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="adv-address-mode">Direcciones por voz</Label>
            <Select value={values.voice_address_mode} onValueChange={(value) => setValues({ ...values, voice_address_mode: value as AdminAdvancedBot["voice_address_mode"] })}>
              <SelectTrigger id="adv-address-mode" className="h-11 w-full rounded-xl"><SelectValue /></SelectTrigger>
              <SelectContent>
                {ADDRESS_MODES.map((mode) => (
                  <SelectItem key={mode.value} value={mode.value}>{mode.label}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="flex min-h-11 items-center justify-between gap-3">
            <Label htmlFor="adv-menu-v2">Menú por categorías (v2)</Label>
            <Switch id="adv-menu-v2" checked={values.voice_menu_v2_enabled} onCheckedChange={(checked) => setValues({ ...values, voice_menu_v2_enabled: checked })} />
          </div>
          <Button className="h-11 rounded-xl" disabled={saving} onClick={save}>
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            Guardar
          </Button>
        </div>
      )}
    </OpsSection>
  )
}
