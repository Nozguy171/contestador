"use client"

import { useEffect, useState } from "react"
import { Loader2, Trash2, Upload } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { applyAdminMenuImport, previewAdminMenuImport, type ImportedMenu } from "@/lib/api"

export function MenuImportDialog({ businessId, open, onClose, onCreated }: { businessId: number; open: boolean; onClose: () => void; onCreated: () => void }) {
  const [menu, setMenu] = useState<ImportedMenu | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (open) setMenu(null)
  }, [open])

  async function read(file: File | undefined) {
    if (!file) return
    setBusy(true)
    try {
      const result = await previewAdminMenuImport(businessId, file)
      if (!result.categories.length) toast.error("No encontramos productos en el archivo.")
      setMenu(result)
    } catch (reason) {
      toast.error(reason instanceof Error ? reason.message : "No se pudo leer el menú.")
    } finally {
      setBusy(false)
    }
  }

  async function create() {
    if (!menu) return
    setBusy(true)
    try {
      const created = await applyAdminMenuImport(businessId, menu)
      toast.success(`${created.products} productos creados`)
      onCreated()
    } catch (reason) {
      toast.error(reason instanceof Error ? reason.message : "No se pudo crear el menú.")
    } finally {
      setBusy(false)
    }
  }

  function update(categoryIndex: number, productIndex: number | null, patch: Record<string, string | number>) {
    if (!menu) return
    setMenu({
      categories: menu.categories.map((category, ci) => {
        if (ci !== categoryIndex) return category
        if (productIndex === null) return { ...category, ...patch }
        return { ...category, products: category.products.map((product, pi) => (pi === productIndex ? { ...product, ...patch } : product)) }
      }),
    })
  }

  function remove(categoryIndex: number, productIndex: number) {
    if (!menu) return
    setMenu({
      categories: menu.categories
        .map((category, ci) => (ci === categoryIndex ? { ...category, products: category.products.filter((_, pi) => pi !== productIndex) } : category))
        .filter((category) => category.products.length),
    })
  }

  const count = menu?.categories.reduce((sum, category) => sum + category.products.length, 0) ?? 0

  return (
    <Dialog open={open} onOpenChange={(value) => !value && onClose()}>
      <DialogContent className="max-h-[90vh] overflow-y-auto rounded-2xl sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Importar menú</DialogTitle>
        </DialogHeader>
        {!menu ? (
          <label className="flex min-h-40 cursor-pointer flex-col items-center justify-center gap-2 rounded-2xl border border-dashed border-border p-6 text-sm text-muted-foreground hover:bg-accent">
            {busy ? <Loader2 className="h-5 w-5 animate-spin" /> : <Upload className="h-5 w-5" />}
            {busy ? "Leyendo menú…" : "Foto o PDF del menú"}
            <input type="file" accept="image/jpeg,image/png,image/webp,application/pdf" className="sr-only" disabled={busy} onChange={(event) => read(event.target.files?.[0])} />
          </label>
        ) : (
          <div className="space-y-5">
            {menu.categories.map((category, ci) => (
              <section key={ci} className="space-y-2">
                <Input aria-label="Categoría" className="h-11 rounded-xl font-medium" value={category.name} onChange={(event) => update(ci, null, { name: event.target.value })} />
                <ul className="space-y-2 pl-3">
                  {category.products.map((product, pi) => (
                    <li key={pi} className="space-y-1">
                      <div className="flex gap-2">
                        <Input aria-label="Producto" className="h-11 flex-1 rounded-xl" value={product.name} onChange={(event) => update(ci, pi, { name: event.target.value })} />
                        <Input aria-label="Precio" type="number" inputMode="decimal" min={0} step="any" className="h-11 w-28 rounded-xl tabular-nums" value={product.price} onChange={(event) => update(ci, pi, { price: Number(event.target.value) || 0 })} />
                        <Button variant="ghost" size="icon" className="size-11 rounded-xl" onClick={() => remove(ci, pi)}>
                          <Trash2 className="h-4 w-4" /><span className="sr-only">Quitar {product.name}</span>
                        </Button>
                      </div>
                      {product.modifiers.length ? (
                        <p className="pl-1 text-xs text-muted-foreground">
                          {product.modifiers.map((modifier) => `${modifier.group}: ${modifier.name}${modifier.price ? ` +$${modifier.price}` : ""}`).join(" · ")}
                        </p>
                      ) : null}
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
        )}
        <DialogFooter className="gap-2">
          <Button type="button" variant="outline" className="h-11 rounded-xl" onClick={onClose}>Cancelar</Button>
          {menu ? (
            <Button className="h-11 rounded-xl" disabled={busy || count === 0} onClick={create}>
              {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
              Crear {count} productos
            </Button>
          ) : null}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
