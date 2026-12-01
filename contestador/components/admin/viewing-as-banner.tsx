"use client"

import { useEffect, useState } from "react"
import { Eye, X } from "lucide-react"
import { exitAdminBusiness, getViewingAs } from "@/lib/api"

/** Shown across the client's panel while a platform admin is inside it. */
export function ViewingAsBanner() {
  const [viewing, setViewing] = useState<ReturnType<typeof getViewingAs>>(null)

  useEffect(() => setViewing(getViewingAs()), [])

  if (!viewing) return null

  function exit() {
    const id = viewing?.id
    exitAdminBusiness()
    window.location.assign(id ? `/admin/negocio?id=${id}` : "/admin")
  }

  return (
    <div className="flex min-h-11 items-center justify-between gap-3 border-b border-warning/40 bg-warning/15 px-4 text-sm font-medium text-foreground">
      <span className="flex min-w-0 items-center gap-2">
        <Eye className="h-4 w-4 shrink-0" />
        <span className="truncate">Viendo como {viewing.name}</span>
      </span>
      <button type="button" onClick={exit} className="inline-flex h-9 shrink-0 items-center gap-1 rounded-lg px-3 hover:bg-warning/20">
        <X className="h-4 w-4" />Salir
      </button>
    </div>
  )
}
