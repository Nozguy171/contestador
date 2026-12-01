"use client"

import { Simulator } from "@/components/admin/simulator"

import { FormEvent, Suspense, useCallback, useEffect, useMemo, useState } from "react"
import Link from "next/link"
import { useRouter, useSearchParams } from "next/navigation"
import { ArrowLeft, ExternalLink, Loader2, Plus } from "lucide-react"
import { toast } from "sonner"
import {
  AdminLayout,
  MonthSelector,
  StatusBadge,
  currentMonth,
  marginTone,
  monthLabel,
  mxn,
  pct,
  usd,
} from "@/components/admin/admin-layout"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Switch } from "@/components/ui/switch"
import { Textarea } from "@/components/ui/textarea"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { SetupLinkDialog, type SetupLink } from "@/components/admin/setup-link-dialog"
import {
  AdvancedBotSection,
  InvoicesSection,
  MenuGapsSection,
  MenuSetupSection,
  NumberSection,
  PromptSection,
  ReadinessSection,
} from "@/components/admin/business-ops"
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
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
  createAdminBusinessUser,
  createAdminSetupLink,
  enterAdminBusiness,
  getAdminBusiness,
  getAdminSettings,
  setAdminBusinessBlocked,
  setAdminUserActive,
  setAdminUserPassword,
  updateAdminBusinessPricing,
  type AdminBusinessDetail,
  type AdminSettings,
  type AdminUser,
  type AdminUserRole,
} from "@/lib/api"
import { cn } from "@/lib/utils"

const ROLE_LABELS: Record<string, string> = {
  owner: "Propietario",
  admin: "Administrador",
  manager: "Gerente",
  agent: "Agente",
  viewer: "Solo lectura",
  staff: "Personal",
}

const NEW_USER_ROLES: AdminUserRole[] = ["owner", "manager", "agent", "viewer"]

function errorMessage(reason: unknown, fallback = "No se pudo completar la operación.") {
  return reason instanceof Error ? reason.message : fallback
}

function ratio(margin: number, charge: number) {
  return charge > 0 ? margin / charge : 0
}

function Section({ title, children, className }: { title: string; children: React.ReactNode; className?: string }) {
  return (
    <Card className={cn("rounded-2xl border-border", className)}>
      <CardContent className="p-5 sm:p-6">
        <h2 className="mb-4 text-sm font-medium">{title}</h2>
        {children}
      </CardContent>
    </Card>
  )
}

function Stat({ label, value, sub, tone }: { label: string; value: string; sub?: string; tone?: string }) {
  return (
    <div>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className={cn("mt-1 text-lg font-semibold tracking-tight tabular-nums", tone)}>{value}</dd>
      {sub ? <dd className="text-xs text-muted-foreground tabular-nums">{sub}</dd> : null}
    </div>
  )
}

function PricingEditor({ business, settings, onSaved }: { business: AdminBusinessDetail; settings: AdminSettings | null; onSaved: () => void }) {
  const [base, setBase] = useState(String(business.pricing.base_mxn))
  const [markup, setMarkup] = useState(String(business.pricing.markup))
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    setBase(String(business.pricing.base_mxn))
    setMarkup(String(business.pricing.markup))
  }, [business.pricing.base_mxn, business.pricing.markup])

  async function save(payload: { base_mxn: number | null; markup: number | null }) {
    setSaving(true)
    try {
      await updateAdminBusinessPricing(business.id, payload)
      toast.success("Precio actualizado")
      onSaved()
    } catch (reason) {
      toast.error(errorMessage(reason))
    } finally {
      setSaving(false)
    }
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    const baseValue = Number(base)
    const markupValue = Number(markup)
    if (!Number.isFinite(baseValue) || baseValue < 0 || !Number.isFinite(markupValue) || markupValue <= 0) {
      toast.error("Revisa los valores.")
      return
    }
    save({ base_mxn: baseValue, markup: markupValue })
  }

  return (
    <Section title="Precio">
      <form onSubmit={handleSubmit} className="space-y-4">
        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-1.5">
            <Label htmlFor="pricing-base">Base mensual (MXN)</Label>
            <Input id="pricing-base" type="number" inputMode="decimal" min={0} step="any" className="h-11 rounded-xl tabular-nums" value={base} onChange={(event) => setBase(event.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="pricing-markup">Multiplicador</Label>
            <Input id="pricing-markup" type="number" inputMode="decimal" min={0} step="any" className="h-11 rounded-xl tabular-nums" value={markup} onChange={(event) => setMarkup(event.target.value)} />
          </div>
        </div>
        <p className="text-xs text-muted-foreground tabular-nums">
          {business.pricing.uses_default ? "Usa predeterminado" : "Personalizado"}
          {settings ? ` · Predeterminado ${mxn.format(settings.base_mxn)} · ×${settings.markup}` : ""}
        </p>
        <div className="flex flex-col gap-2 sm:flex-row">
          <Button type="submit" className="h-11 rounded-xl" disabled={saving}>
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            Guardar
          </Button>
          <Button type="button" variant="outline" className="h-11 rounded-xl" disabled={saving || business.pricing.uses_default} onClick={() => save({ base_mxn: null, markup: null })}>
            Usar predeterminado
          </Button>
        </div>
      </form>
    </Section>
  )
}

function HistorySection({ business }: { business: AdminBusinessDetail }) {
  return (
    <Section title="Últimos 6 meses">
        {business.history.length ? (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-xs text-muted-foreground">
                  <th className="py-2 text-left font-normal">Mes</th>
                  <th className="py-2 text-left font-normal"><span className="sr-only">Cerrado</span></th>
                  <th className="py-2 text-right font-normal">Llamadas</th>
                  <th className="py-2 text-right font-normal">Costo</th>
                  <th className="py-2 text-right font-normal">Cobro</th>
                  <th className="py-2 text-right font-normal">Margen</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {business.history.map((row) => (
                  <tr key={row.month}>
                    <td className="py-2 pr-3 whitespace-nowrap first-letter:uppercase">{monthLabel(row.month, true)}</td>
                    <td className="py-2 text-xs text-muted-foreground">{row.closed ? "Cerrado" : ""}</td>
                    <td className="py-2 pl-3 text-right tabular-nums">{row.calls}</td>
                    <td className="py-2 pl-3 text-right tabular-nums">{mxn.format(row.provider_mxn)}</td>
                    <td className="py-2 pl-3 text-right tabular-nums">{mxn.format(row.charge_mxn)}</td>
                    <td className={cn("py-2 pl-3 text-right font-medium tabular-nums", marginTone(row.margin_mxn))}>{mxn.format(row.margin_mxn)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
    </Section>
  )
}

function PasswordDialog({ user, onClose }: { user: AdminUser | null; onClose: () => void }) {
  const [password, setPassword] = useState("")
  const [confirm, setConfirm] = useState("")
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    setPassword("")
    setConfirm("")
    setError("")
  }, [user])

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (!user) return
    if (password.length < 8) return setError("Mínimo 8 caracteres.")
    if (password !== confirm) return setError("Las contraseñas no coinciden.")
    setSaving(true)
    try {
      await setAdminUserPassword(user.id, password)
      toast.success("Contraseña actualizada")
      onClose()
    } catch (reason) {
      setError(errorMessage(reason))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog open={Boolean(user)} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="rounded-2xl sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Cambiar contraseña</DialogTitle>
          <p className="text-sm text-muted-foreground">{user?.email}</p>
        </DialogHeader>
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="new-password">Nueva contraseña</Label>
            <Input id="new-password" type="password" autoComplete="new-password" minLength={8} className="h-11 rounded-xl" value={password} onChange={(event) => setPassword(event.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="confirm-password">Confirmar contraseña</Label>
            <Input id="confirm-password" type="password" autoComplete="new-password" minLength={8} className="h-11 rounded-xl" value={confirm} onChange={(event) => setConfirm(event.target.value)} />
          </div>
          {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
          <DialogFooter className="gap-2">
            <Button type="button" variant="outline" className="h-11 rounded-xl" onClick={onClose}>Cancelar</Button>
            <Button type="submit" className="h-11 rounded-xl" disabled={saving}>
              {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
              Guardar
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function AddUserDialog({ businessId, open, onClose, onCreated }: { businessId: number; open: boolean; onClose: () => void; onCreated: (link: SetupLink) => void }) {
  const [name, setName] = useState("")
  const [email, setEmail] = useState("")
  const [role, setRole] = useState<AdminUserRole>("manager")
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    if (!open) return
    setName("")
    setEmail("")
    setRole("manager")
    setError("")
  }, [open])

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (!name.trim() || !email.trim()) return setError("Completa nombre y correo.")
    setSaving(true)
    try {
      const result = await createAdminBusinessUser(businessId, { name: name.trim(), email: email.trim(), role })
      onCreated({ title: "Usuario agregado", name: name.trim(), email: result.user.email, url: result.setup_url })
    } catch (reason) {
      setError(errorMessage(reason))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={(value) => !value && onClose()}>
      <DialogContent className="rounded-2xl sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Agregar usuario</DialogTitle>
        </DialogHeader>
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="nu-name">Nombre</Label>
            <Input id="nu-name" className="h-11 rounded-xl" autoComplete="off" value={name} onChange={(event) => setName(event.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="nu-email">Correo</Label>
            <Input id="nu-email" type="email" className="h-11 rounded-xl" autoComplete="off" value={email} onChange={(event) => setEmail(event.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="nu-role">Rol</Label>
            <Select value={role} onValueChange={(value) => setRole(value as AdminUserRole)}>
              <SelectTrigger id="nu-role" className="h-11 w-full rounded-xl"><SelectValue /></SelectTrigger>
              <SelectContent>
                {NEW_USER_ROLES.map((value) => (
                  <SelectItem key={value} value={value}>{ROLE_LABELS[value]}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
          <DialogFooter className="gap-2">
            <Button type="button" variant="outline" className="h-11 rounded-xl" onClick={onClose}>Cancelar</Button>
            <Button type="submit" className="h-11 rounded-xl" disabled={saving}>
              {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
              Agregar
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function UsersSection({ businessId, users, onChanged }: { businessId: number; users: AdminUser[]; onChanged: () => void }) {
  const [passwordUser, setPasswordUser] = useState<AdminUser | null>(null)
  const [busyId, setBusyId] = useState<number | null>(null)
  const [adding, setAdding] = useState(false)
  const [link, setLink] = useState<SetupLink | null>(null)

  async function resetLink(user: AdminUser) {
    setBusyId(user.id)
    try {
      const result = await createAdminSetupLink(user.id)
      setLink({ title: "Enlace para restablecer", name: user.name, email: user.email, url: result.setup_url })
    } catch (reason) {
      toast.error(errorMessage(reason))
    } finally {
      setBusyId(null)
    }
  }

  async function toggleActive(user: AdminUser) {
    setBusyId(user.id)
    try {
      await setAdminUserActive(user.id, !user.is_active)
      toast.success(user.is_active ? "Usuario desactivado" : "Usuario activado")
      onChanged()
    } catch (reason) {
      toast.error(errorMessage(reason))
    } finally {
      setBusyId(null)
    }
  }

  return (
    <Section title="Usuarios">
      <Button variant="outline" className="mb-2 h-11 w-full rounded-xl sm:w-auto" onClick={() => setAdding(true)}>
        <Plus className="h-4 w-4" />
        Agregar usuario
      </Button>
      {users.length === 0 ? (
        <p className="text-sm text-muted-foreground">Sin usuarios.</p>
      ) : (
        <ul className="divide-y divide-border">
          {users.map((user) => (
            <li key={user.id} className="flex flex-col gap-3 py-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="truncate font-medium">{user.name}</p>
                  <span className="rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground">{ROLE_LABELS[user.role] ?? user.role}</span>
                  {!user.is_active ? <span className="rounded-full border border-warning/25 bg-warning/10 px-2 py-0.5 text-xs text-warning">Inactivo</span> : null}
                </div>
                <p className="truncate text-sm text-muted-foreground">{user.email}</p>
              </div>
              <div className="grid shrink-0 grid-cols-2 gap-2 sm:flex">
                <Button variant="outline" className="h-11 rounded-xl" disabled={busyId === user.id} onClick={() => resetLink(user)}>
                  Enlace para restablecer
                </Button>
                <Button variant="outline" className="h-11 rounded-xl" onClick={() => setPasswordUser(user)}>
                  Cambiar contraseña
                </Button>
                <Button variant="outline" className={cn("col-span-2 h-11 rounded-xl", user.is_active && "text-destructive hover:text-destructive")} disabled={busyId === user.id} onClick={() => toggleActive(user)}>
                  {user.is_active ? "Desactivar" : "Activar"}
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}
      <PasswordDialog user={passwordUser} onClose={() => setPasswordUser(null)} />
      <AddUserDialog
        businessId={businessId}
        open={adding}
        onClose={() => setAdding(false)}
        onCreated={(created) => {
          setAdding(false)
          setLink(created)
          onChanged()
        }}
      />
      <SetupLinkDialog link={link} onClose={() => setLink(null)} />
    </Section>
  )
}

function BlockSection({ business, onChanged }: { business: AdminBusinessDetail; onChanged: () => void }) {
  const [message, setMessage] = useState(business.blocked_message ?? "")
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [saving, setSaving] = useState(false)

  useEffect(() => setMessage(business.blocked_message ?? ""), [business.blocked_message])

  async function apply(blocked: boolean) {
    setSaving(true)
    try {
      await setAdminBusinessBlocked(business.id, blocked, message.trim() || undefined)
      toast.success(blocked ? "Cuenta bloqueada" : "Cuenta desbloqueada")
      setConfirmOpen(false)
      onChanged()
    } catch (reason) {
      toast.error(errorMessage(reason))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Section title="Bloquear cuenta" className={business.is_blocked ? "border-destructive/30" : undefined}>
      <div className="space-y-4">
        <div className="flex min-h-11 items-center justify-between gap-3">
          <Label htmlFor="block-switch" className="text-sm">{business.is_blocked ? "Bloqueada" : "Activa"}</Label>
          <Switch
            id="block-switch"
            checked={business.is_blocked}
            disabled={saving}
            onCheckedChange={(checked) => (checked ? setConfirmOpen(true) : apply(false))}
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="block-message">Mensaje</Label>
          <Textarea id="block-message" rows={3} className="rounded-xl" value={message} onChange={(event) => setMessage(event.target.value)} />
        </div>
      </div>
      <AlertDialog open={confirmOpen} onOpenChange={setConfirmOpen}>
        <AlertDialogContent className="rounded-2xl">
          <AlertDialogHeader>
            <AlertDialogTitle>¿Bloquear {business.name}?</AlertDialogTitle>
            <AlertDialogDescription>{message.trim() || "Sin mensaje"}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel className="h-11 rounded-xl">Cancelar</AlertDialogCancel>
            <AlertDialogAction
              className="h-11 rounded-xl bg-destructive text-destructive-foreground hover:bg-destructive/90"
              disabled={saving}
              onClick={(event) => {
                event.preventDefault()
                apply(true)
              }}
            >
              Bloquear
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </Section>
  )
}

function BusinessDetail() {
  const searchParams = useSearchParams()
  const id = searchParams.get("id") ?? ""
  const [month, setMonth] = useState(currentMonth)
  const [business, setBusiness] = useState<AdminBusinessDetail | null>(null)
  const [settings, setSettings] = useState<AdminSettings | null>(null)
  const [error, setError] = useState("")

  const load = useCallback(() => {
    if (!id) return
    getAdminBusiness(id, month)
      .then((data) => {
        setBusiness(data)
        setError("")
      })
      .catch((reason) => setError(errorMessage(reason, "No se pudo cargar el negocio.")))
  }, [id, month])

  useEffect(() => {
    setBusiness(null)
    load()
  }, [load])

  useEffect(() => {
    getAdminSettings().then(setSettings).catch(() => setSettings(null))
  }, [])

  const [entering, setEntering] = useState(false)
  const router = useRouter()

  async function openPanel() {
    if (!business) return
    setEntering(true)
    try {
      await enterAdminBusiness(business.id)
      router.push("/")
    } catch (reason) {
      toast.error(errorMessage(reason))
      setEntering(false)
    }
  }

  const maxCharge = useMemo(() => Math.max(0.01, ...(business?.daily.map((day) => day.charge_mxn) ?? [0])), [business])

  if (!id) {
    return <p className="py-10 text-center text-sm text-muted-foreground">Negocio no encontrado.</p>
  }

  const stats = business?.stats

  return (
    <div className="space-y-6">
      <Button asChild variant="ghost" className="-ml-3 h-11 rounded-xl text-muted-foreground">
        <Link href="/admin"><ArrowLeft className="h-4 w-4" />Negocios</Link>
      </Button>

      {error ? <p className="rounded-xl border border-destructive/30 bg-destructive/10 p-4 text-sm text-destructive">{error}</p> : null}

      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-semibold tracking-tight">{business?.name ?? "…"}</h1>
            {business ? <StatusBadge blocked={business.is_blocked} /> : null}
          </div>
          {business ? (
            <p className="mt-1 text-sm text-muted-foreground">
              {[business.twilio_phone_number, business.owners.join(", ")].filter(Boolean).join(" · ")}
            </p>
          ) : null}
        </div>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
          {business ? (
            <Button variant="outline" className="h-11 rounded-xl" disabled={entering} onClick={openPanel}>
              {entering ? <Loader2 className="h-4 w-4 animate-spin" /> : <ExternalLink className="h-4 w-4" />}
              Abrir panel de este negocio
            </Button>
          ) : null}
          <MonthSelector month={month} onChange={setMonth} />
        </div>
      </div>

      {!business || !stats ? (
        <p className="py-10 text-center text-sm text-muted-foreground">{error ? "" : "Cargando…"}</p>
      ) : (
        <>
          <Section title="Mes">
            <dl className="grid grid-cols-2 gap-x-4 gap-y-5 sm:grid-cols-3 lg:grid-cols-5">
              <Stat label="Llamadas" value={stats.calls.toLocaleString("es-MX")} sub={`${stats.minutes.toLocaleString("es-MX")} min`} />
              <Stat label="Pedidos" value={stats.orders.toLocaleString("es-MX")} sub={mxn.format(business.order_revenue_mxn)} />
              <Stat label="Costo proveedor" value={mxn.format(stats.provider_mxn)} sub={`Twilio ${usd.format(stats.twilio_usd)} · Gemini ${usd.format(stats.gemini_usd)}`} />
              <Stat label="Cobro" value={mxn.format(stats.charge_mxn)} />
              <Stat label="Margen" value={mxn.format(stats.margin_mxn)} sub={pct.format(ratio(stats.margin_mxn, stats.charge_mxn))} tone={marginTone(stats.margin_mxn)} />
              <Stat label="Costo por llamada" value={mxn.format(stats.cost_per_call_mxn)} />
            </dl>
            {stats.calls_without_cost > 0 ? (
              <p className="mt-4 text-xs text-muted-foreground">{stats.calls_without_cost} llamadas sin costo final</p>
            ) : null}

            {business.daily.length ? (
              <div className="mt-6 flex h-36 items-end gap-1 pb-6" aria-label="Cobro por día">
                {business.daily.map((day) => (
                  <div key={day.date} className="group relative flex h-full flex-1 flex-col items-center justify-end" title={`${day.date}: ${day.calls} llamadas, ${mxn.format(day.charge_mxn)}`}>
                    <div className="w-full max-w-8 rounded-t-md bg-brand/80 transition-colors group-hover:bg-brand" style={{ height: `${Math.max(4, (day.charge_mxn / maxCharge) * 100)}%` }} />
                    <span className="mt-2 text-[10px] text-muted-foreground tabular-nums">{Number(day.date.slice(8))}</span>
                  </div>
                ))}
              </div>
            ) : null}
          </Section>

          <ReadinessSection items={business.readiness} />

          <div className="grid gap-6 lg:grid-cols-2">
            <div className="space-y-6">
              <InvoicesSection invoices={business.invoices} onChanged={load} />
              <NumberSection business={business} settings={settings} onChanged={load} />
              <PricingEditor business={business} settings={settings} onSaved={load} />
              <BlockSection business={business} onChanged={load} />
            </div>
            <div className="space-y-6">
              {settings ? (
                <Simulator
                  key={`${business.id}-${month}`}
                  initial={{
                    businesses: 1,
                    // Fewer than 20 calls is not a usable sample; project a typical month instead.
                    calls: business.stats.calls >= 20 ? business.stats.calls : 300,
                    minutes: business.stats.calls >= 20 ? business.stats.avg_minutes : 2,
                    costPerMinUsd: business.stats.calls >= 20 && business.stats.cost_per_minute_usd ? business.stats.cost_per_minute_usd : settings.est_cost_per_min_usd,
                    base: business.pricing.base_mxn,
                    markup: business.pricing.markup,
                  }}
                  current={{ base: business.pricing.base_mxn, markup: business.pricing.markup }}
                  usdMxn={settings.usd_mxn}
                />
              ) : null}
              <HistorySection business={business} />
            </div>
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <div className="space-y-6">
              <MenuSetupSection business={business} onChanged={load} />
              <MenuGapsSection gaps={business.menu_gaps} />
            </div>
            <div className="space-y-6">
              <PromptSection businessId={business.id} />
              <AdvancedBotSection businessId={business.id} />
            </div>
          </div>

          <UsersSection businessId={business.id} users={business.users} onChanged={load} />

          {business.admin_access.length ? (
            <Section title="Entradas de administradores">
              <ul className="space-y-1 text-sm text-muted-foreground">
                {business.admin_access.map((item) => (
                  <li key={`${item.email}-${item.at}`} className="tabular-nums">
                    {item.email} · {new Date(item.at).toLocaleString("es-MX", { timeZone: "America/Tijuana" })}
                  </li>
                ))}
              </ul>
            </Section>
          ) : null}
        </>
      )}
    </div>
  )
}

export default function AdminBusinessPage() {
  return (
    <AdminLayout>
      <Suspense fallback={null}>
        <BusinessDetail />
      </Suspense>
    </AdminLayout>
  )
}
