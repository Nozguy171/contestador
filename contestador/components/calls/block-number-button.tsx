"use client"

import { useEffect, useState } from "react"
import { Ban } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { setCustomerBlocked } from "@/lib/api"

/** Bloquea o desbloquea un número: el bot ya no le contesta. */
export function BlockNumberButton({ customerId, blocked, onChange }: { customerId?: string; blocked?: boolean; onChange?: (blocked: boolean) => void }) {
  const [isBlocked, setIsBlocked] = useState(Boolean(blocked))
  const [isSaving, setIsSaving] = useState(false)

  useEffect(() => setIsBlocked(Boolean(blocked)), [blocked])

  if (!customerId) return null

  async function toggle() {
    if (!customerId) return
    const next = !isBlocked
    if (next && !window.confirm("¿Bloquear este número? El bot ya no le contestará.")) return
    try {
      setIsSaving(true)
      await setCustomerBlocked(customerId, next)
      setIsBlocked(next)
      onChange?.(next)
      toast.success(next ? "Número bloqueado" : "Número desbloqueado")
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "No se pudo cambiar.")
    } finally {
      setIsSaving(false)
    }
  }

  return (
    <Button size="sm" variant={isBlocked ? "secondary" : "outline"} className={`rounded-xl ${isBlocked ? "" : "text-destructive"}`} disabled={isSaving} onClick={() => void toggle()}>
      <Ban className="mr-1 h-4 w-4" />{isBlocked ? "Desbloquear" : "Bloquear número"}
    </Button>
  )
}
