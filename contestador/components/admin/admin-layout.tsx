"use client"

import { useEffect, useState } from "react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { ChevronLeft, ChevronRight, LogOut, ShieldCheck } from "lucide-react"
import { Button } from "@/components/ui/button"
import { ThemeToggle } from "@/components/dashboard/theme-toggle"
import { clearSession, getStoredBusinesses, getStoredToken, isPlatformAdmin } from "@/lib/api"
import { cn } from "@/lib/utils"

export const mxn = new Intl.NumberFormat("es-MX", { style: "currency", currency: "MXN" })
export const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 4 })
export const pct = new Intl.NumberFormat("es-MX", { style: "percent", maximumFractionDigits: 1 })

// Billing months are cut in Tijuana time, same as the backend.
export function currentMonth() {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "America/Tijuana", year: "numeric", month: "2-digit" }).format(new Date())
}

export function shiftMonth(month: string, delta: number) {
  const [year, value] = month.split("-").map(Number)
  const date = new Date(Date.UTC(year, value - 1 + delta, 1))
  return `${date.getUTCFullYear()}-${String(date.getUTCMonth() + 1).padStart(2, "0")}`
}

export function monthLabel(month: string, short = false) {
  const [year, value] = month.split("-").map(Number)
  return new Date(Date.UTC(year, value - 1, 15)).toLocaleDateString("es-MX", { month: short ? "short" : "long", year: "numeric", timeZone: "UTC" })
}

export function marginTone(value: number) {
  return value < 0 ? "text-destructive" : "text-success"
}

export function MonthSelector({ month, onChange }: { month: string; onChange: (month: string) => void }) {
  return (
    <div className="flex items-center gap-2">
      <Button variant="outline" size="icon" className="size-11 rounded-xl" onClick={() => onChange(shiftMonth(month, -1))}>
        <ChevronLeft className="h-4 w-4" /><span className="sr-only">Mes anterior</span>
      </Button>
      <span className="min-w-32 text-center text-sm font-medium first-letter:uppercase">{monthLabel(month)}</span>
      <Button variant="outline" size="icon" className="size-11 rounded-xl" disabled={month >= currentMonth()} onClick={() => onChange(shiftMonth(month, 1))}>
        <ChevronRight className="h-4 w-4" /><span className="sr-only">Mes siguiente</span>
      </Button>
    </div>
  )
}

export function StatusBadge({ blocked }: { blocked: boolean }) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium",
        blocked ? "border-destructive/25 bg-destructive/10 text-destructive" : "border-success/25 bg-success/10 text-success"
      )}
    >
      {blocked ? "Bloqueado" : "Activo"}
    </span>
  )
}

const HEALTH_TONE = {
  green: "bg-success",
  yellow: "bg-warning",
  red: "bg-destructive",
} as const

export function HealthDot({ level, signals }: { level: keyof typeof HEALTH_TONE; signals: string[] }) {
  const label = signals.length ? signals.join(" · ") : "Sin alertas"
  return (
    <span className="inline-flex items-center gap-2" title={label}>
      <span className={cn("size-2.5 shrink-0 rounded-full", HEALTH_TONE[level])} />
      <span className="sr-only">{label}</span>
    </span>
  )
}

export function AdminLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter()
  const [isReady, setIsReady] = useState(false)
  const [hasBusiness, setHasBusiness] = useState(false)

  useEffect(() => {
    if (!getStoredToken()) {
      router.replace("/login")
      return
    }
    if (!isPlatformAdmin()) {
      router.replace("/")
      return
    }
    setHasBusiness(getStoredBusinesses().length > 0)
    setIsReady(true)
  }, [router])

  function handleSignOut() {
    clearSession()
    router.replace("/login")
  }

  if (!isReady) return null

  return (
    <div className="min-h-screen bg-background">
      <header className="sticky top-0 z-30 border-b border-border bg-background/80 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-2 px-4 lg:px-6">
          <Link href="/admin" className="flex items-center gap-2">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-brand shadow-sm">
              <ShieldCheck className="h-5 w-5 text-brand-foreground" />
            </div>
            <span className="text-base font-semibold tracking-tight">Administración</span>
          </Link>
          <div className="flex items-center gap-1">
            <Button asChild variant="ghost" className="h-11 rounded-xl">
              <Link href="/admin/llamadas">Llamadas</Link>
            </Button>
            {hasBusiness ? (
              <Button asChild variant="ghost" className="hidden h-11 rounded-xl sm:inline-flex">
                <Link href="/">Mi negocio</Link>
              </Button>
            ) : null}
            <ThemeToggle />
            <Button variant="ghost" size="icon" className="size-11 rounded-xl" onClick={handleSignOut}>
              <LogOut className="h-5 w-5" /><span className="sr-only">Cerrar sesión</span>
            </Button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-6xl p-4 sm:p-6">{children}</main>
    </div>
  )
}
