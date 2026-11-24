"use client"

import { FormEvent, Suspense, useEffect, useState } from "react"
import Link from "next/link"
import { useRouter, useSearchParams } from "next/navigation"
import { ArrowRight, Loader2, Lock, PhoneCall } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { getPasswordSetup, submitPasswordSetup } from "@/lib/api"

const inputClass =
  "flex h-11 w-full rounded-xl border border-input bg-background pl-10 pr-4 text-sm text-foreground outline-none transition focus:border-primary focus:ring-2 focus:ring-primary/15"

function SetPasswordContent() {
  const router = useRouter()
  const token = useSearchParams().get("token") ?? ""
  const [account, setAccount] = useState<{ email: string; name: string } | null>(null)
  const [invalid, setInvalid] = useState(false)
  const [password, setPassword] = useState("")
  const [confirm, setConfirm] = useState("")
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    if (!token) {
      setInvalid(true)
      return
    }
    getPasswordSetup(token).then(setAccount).catch(() => setInvalid(true))
  }, [token])

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setError("")
    if (password.length < 8) return setError("Mínimo 8 caracteres.")
    if (password !== confirm) return setError("Las contraseñas no coinciden.")
    setSaving(true)
    try {
      await submitPasswordSetup(token, password)
      toast.success("Contraseña guardada")
      router.replace(`/login?email=${encodeURIComponent(account?.email ?? "")}`)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo guardar.")
      setSaving(false)
    }
  }

  return (
    <main className="relative flex min-h-screen items-center justify-center bg-background p-6">
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_top_left,color-mix(in_oklch,var(--brand)_10%,transparent),transparent_45%)]" />
      <div className="relative w-full max-w-md">
        <div className="mb-8 flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-primary text-primary-foreground shadow-sm">
            <PhoneCall className="h-5 w-5" />
          </div>
          <p className="text-sm font-medium text-foreground">VoiceOrder AI</p>
        </div>

        <Card className="border-border shadow-sm">
          <CardHeader className="space-y-2">
            <CardTitle className="text-2xl font-semibold tracking-tight">
              {invalid ? "Enlace no válido" : "Crea tu contraseña"}
            </CardTitle>
            {account ? <CardDescription className="break-all">{account.email}</CardDescription> : null}
          </CardHeader>
          <CardContent>
            {invalid ? (
              <Button asChild variant="outline" className="h-11 w-full rounded-xl">
                <Link href="/login">Ir a iniciar sesión</Link>
              </Button>
            ) : !account ? (
              <div className="flex justify-center py-6">
                <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
                <span className="sr-only">Cargando</span>
              </div>
            ) : (
              <form className="space-y-5" onSubmit={handleSubmit}>
                <div className="space-y-2">
                  <label htmlFor="password" className="text-sm font-medium text-foreground">Contraseña</label>
                  <div className="relative">
                    <Lock className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                    <input id="password" type="password" autoComplete="new-password" minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} className={inputClass} />
                  </div>
                </div>
                <div className="space-y-2">
                  <label htmlFor="confirm" className="text-sm font-medium text-foreground">Confirmar contraseña</label>
                  <div className="relative">
                    <Lock className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                    <input id="confirm" type="password" autoComplete="new-password" minLength={8} value={confirm} onChange={(e) => setConfirm(e.target.value)} className={inputClass} />
                  </div>
                </div>
                {error ? (
                  <div role="alert" className="rounded-xl border border-destructive/25 bg-destructive/10 px-4 py-3 text-sm text-destructive">{error}</div>
                ) : null}
                <Button className="h-11 w-full rounded-xl" type="submit" disabled={saving}>
                  {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
                  Guardar
                  {!saving ? <ArrowRight className="h-4 w-4" /> : null}
                </Button>
              </form>
            )}
          </CardContent>
        </Card>
      </div>
    </main>
  )
}

export default function SetPasswordPage() {
  return (
    <Suspense fallback={null}>
      <SetPasswordContent />
    </Suspense>
  )
}
