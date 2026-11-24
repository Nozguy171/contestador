"use client"

import { Copy, MessageCircle } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"

export type SetupLink = { title: string; name: string; email: string; url: string }

export function SetupLinkDialog({ link, onClose }: { link: SetupLink | null; onClose: () => void }) {
  const text = link ? `Hola ${link.name}, crea tu contraseña para entrar al panel (${link.email}): ${link.url}` : ""

  async function copy() {
    if (!link) return
    try {
      await navigator.clipboard.writeText(link.url)
      toast.success("Enlace copiado")
    } catch {
      toast.error("No se pudo copiar.")
    }
  }

  return (
    <Dialog open={Boolean(link)} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="rounded-2xl sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{link?.title}</DialogTitle>
          <DialogDescription>{link?.email}</DialogDescription>
        </DialogHeader>
        <p className="break-all rounded-xl border border-border bg-muted p-3 font-mono text-xs select-all">{link?.url}</p>
        <div className="flex flex-col gap-2 sm:flex-row">
          <Button className="h-11 flex-1 rounded-xl" onClick={copy}>
            <Copy className="h-4 w-4" />
            Copiar enlace
          </Button>
          <Button asChild variant="outline" className="h-11 flex-1 rounded-xl">
            <a href={`https://wa.me/?text=${encodeURIComponent(text)}`} target="_blank" rel="noopener noreferrer">
              <MessageCircle className="h-4 w-4" />
              Enviar por WhatsApp
            </a>
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  )
}
