"use client"

import { useRouter } from "next/navigation"
import { Lock, MessageCircle } from "lucide-react"
import { Button } from "@/components/ui/button"
import { clearSession, type BusinessBlockedDetail } from "@/lib/api"

export function BlockedScreen({ message, contact }: BusinessBlockedDetail) {
  const router = useRouter()
  const digits = contact?.phone?.replace(/\D/g, "") ?? ""

  function handleSignOut() {
    clearSession()
    router.replace("/login")
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-background p-4">
      <div className="w-full max-w-md rounded-2xl border border-border bg-card p-6 text-center shadow-sm sm:p-8">
        <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-brand/15 text-brand">
          <Lock className="h-6 w-6" />
        </div>
        <h1 className="mt-5 text-2xl font-semibold tracking-tight">Tu cuenta está suspendida</h1>
        {message ? <p className="mt-3 whitespace-pre-line text-sm text-muted-foreground">{message}</p> : null}
        {contact?.name ? <p className="mt-4 text-sm font-medium">Comunícate con {contact.name}</p> : null}
        <div className="mt-6 flex flex-col gap-2">
          {digits ? (
            <Button asChild className="h-11 rounded-xl">
              <a href={`https://wa.me/${digits}`} target="_blank" rel="noopener noreferrer">
                <MessageCircle className="h-4 w-4" />
                Escribir por WhatsApp
              </a>
            </Button>
          ) : null}
          <Button variant="outline" className="h-11 rounded-xl" onClick={handleSignOut}>
            Cerrar sesión
          </Button>
        </div>
      </div>
    </main>
  )
}
