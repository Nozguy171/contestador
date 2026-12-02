"use client"

import { useEffect, useState } from "react"
import { ImagePlus, Loader2, Trash2, Upload } from "lucide-react"
import { toast } from "sonner"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import type { ImportedMenu, MenuImportResult } from "@/lib/api"

const MAX_FILES = 8
const ACCEPT = "image/jpeg,image/png,image/webp,application/pdf"

// Las fotos del celular pesan 3-8 MB: se achican a 2000 px en JPEG antes de subir. Los PDF van tal cual.
async function shrink(file: File): Promise<File> {
  if (!file.type.startsWith("image/")) return file
  try {
    const bitmap = await createImageBitmap(file)
    const scale = Math.min(1, 2000 / Math.max(bitmap.width, bitmap.height))
    const canvas = document.createElement("canvas")
    canvas.width = Math.round(bitmap.width * scale)
    canvas.height = Math.round(bitmap.height * scale)
    canvas.getContext("2d")?.drawImage(bitmap, 0, 0, canvas.width, canvas.height)
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.85))
    return blob ? new File([blob], file.name.replace(/\.\w+$/, "") + ".jpg", { type: "image/jpeg" }) : file
  } catch {
    return file
  }
}

export function MenuImportDialog({
  open,
  onClose,
  onCreated,
  preview,
  apply,
}: {
  open: boolean
  onClose: () => void
  onCreated: () => void
  preview: (files: File[]) => Promise<ImportedMenu>
  apply: (menu: ImportedMenu) => Promise<MenuImportResult>
}) {
  const [files, setFiles] = useState<File[]>([])
  const [menu, setMenu] = useState<ImportedMenu | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (open) {
      setMenu(null)
      setFiles([])
    }
  }, [open])

  function add(list: FileList | null) {
    if (!list?.length) return
    const next = [...files, ...Array.from(list)]
    if (next.length > MAX_FILES) toast.error(`Máximo ${MAX_FILES} fotos o páginas por menú.`)
    setFiles(next.slice(0, MAX_FILES))
  }

  async function read() {
    if (!files.length) return
    setBusy(true)
    try {
      const result = await preview(await Promise.all(files.map(shrink)))
      if (!result.categories.length) toast.error("No encontramos productos. Prueba con fotos más claras.")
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
      const created = await apply(menu)
      toast.success(
        `${created.products} productos creados` + (created.skipped ? ` · ${created.skipped} ya existían y no se duplicaron` : ""),
      )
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

  const products = menu?.categories.flatMap((category) => category.products) ?? []
  const count = products.filter((product) => !product.exists).length
  const repeated = products.length - count

  return (
    <Dialog open={open} onOpenChange={(value) => !value && !busy && onClose()}>
      <DialogContent className="max-h-[90vh] overflow-y-auto rounded-2xl sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Importar menú</DialogTitle>
        </DialogHeader>
        {!menu ? (
          <div className="space-y-3">
            <label className="flex min-h-36 cursor-pointer flex-col items-center justify-center gap-2 rounded-2xl border border-dashed border-border p-6 text-center text-sm text-muted-foreground hover:bg-accent">
              {files.length ? <ImagePlus className="h-5 w-5" /> : <Upload className="h-5 w-5" />}
              {files.length ? "Agregar otra foto o página" : "Fotos o PDF del menú (todas las páginas)"}
              <input type="file" multiple accept={ACCEPT} className="sr-only" disabled={busy} onChange={(event) => { add(event.target.files); event.target.value = "" }} />
            </label>
            {files.length ? (
              <ul className="space-y-1.5">
                {files.map((file, index) => (
                  <li key={`${file.name}-${index}`} className="flex items-center gap-2 rounded-xl border border-border px-3 py-2 text-sm">
                    <span className="min-w-0 flex-1 truncate">{file.name}</span>
                    <Button variant="ghost" size="icon" className="size-9 rounded-lg" disabled={busy} onClick={() => setFiles(files.filter((_, i) => i !== index))}>
                      <Trash2 className="h-4 w-4" /><span className="sr-only">Quitar {file.name}</span>
                    </Button>
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : (
          <div className="space-y-5">
            {repeated ? (
              <p className="rounded-xl bg-muted px-3 py-2 text-sm text-muted-foreground">
                {repeated} {repeated === 1 ? "producto ya está" : "productos ya están"} en tu menú. No se van a duplicar.
              </p>
            ) : null}
            {menu.categories.map((category, ci) => (
              <section key={ci} className="space-y-2">
                <Input aria-label="Categoría" className="h-11 rounded-xl font-medium" value={category.name} onChange={(event) => update(ci, null, { name: event.target.value })} />
                <ul className="space-y-2 pl-3">
                  {category.products.map((product, pi) => (
                    <li key={pi} className={`space-y-1 ${product.exists ? "opacity-60" : ""}`}>
                      <div className="flex items-center gap-2">
                        <Input aria-label="Producto" className="h-11 flex-1 rounded-xl" value={product.name} disabled={product.exists} onChange={(event) => update(ci, pi, { name: event.target.value })} />
                        {product.exists ? (
                          <Badge variant="secondary" className="shrink-0 rounded-lg">Ya existe</Badge>
                        ) : (
                          <Input aria-label="Precio" type="number" inputMode="decimal" min={0} step="any" className="h-11 w-28 rounded-xl tabular-nums" value={product.price} onChange={(event) => update(ci, pi, { price: Number(event.target.value) || 0 })} />
                        )}
                        <Button variant="ghost" size="icon" className="size-11 rounded-xl" onClick={() => remove(ci, pi)}>
                          <Trash2 className="h-4 w-4" /><span className="sr-only">Quitar {product.name}</span>
                        </Button>
                      </div>
                      {product.aliases?.length ? (
                        <p className="pl-1 text-xs text-muted-foreground">También le dicen: {product.aliases.join(", ")}</p>
                      ) : null}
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
          <Button type="button" variant="outline" className="h-11 rounded-xl" disabled={busy} onClick={onClose}>Cancelar</Button>
          {menu ? (
            <Button className="h-11 rounded-xl" disabled={busy || count === 0} onClick={create}>
              {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
              Crear {count} productos
            </Button>
          ) : (
            <Button className="h-11 rounded-xl" disabled={busy || !files.length} onClick={read}>
              {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
              {busy ? "Leyendo menú…" : `Leer ${files.length || ""} ${files.length === 1 ? "archivo" : "archivos"}`}
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
