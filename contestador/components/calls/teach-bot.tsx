"use client"

import { useEffect, useState } from "react"
import { GraduationCap } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { listProducts, teachProductAlias } from "@/lib/api"

type ProductOption = { id: string; name: string }

/**
 * "Enséñale al bot": la frase que el cliente usó se vuelve otro nombre del producto.
 * `selection` llega de lo que el usuario marcó en la transcripción.
 */
export function TeachBot({ selection }: { selection: string }) {
  const [phrase, setPhrase] = useState("")
  const [productId, setProductId] = useState("")
  const [products, setProducts] = useState<ProductOption[]>([])
  const [isSaving, setIsSaving] = useState(false)

  useEffect(() => {
    listProducts()
      .then(({ products: items }) => setProducts(items.map((item) => ({ id: item.id, name: item.name }))))
      .catch(() => setProducts([]))
  }, [])

  useEffect(() => {
    if (selection) setPhrase(selection.slice(0, 80))
  }, [selection])

  async function save() {
    if (!phrase.trim() || !productId) return
    try {
      setIsSaving(true)
      toast.success((await teachProductAlias(productId, phrase.trim())) ?? "Listo, el bot ya lo entiende.")
      setPhrase("")
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "No se pudo guardar.")
    } finally {
      setIsSaving(false)
    }
  }

  return (
    <div className="space-y-2 rounded-xl border border-dashed border-border p-3">
      <p className="flex items-center gap-2 text-sm font-medium"><GraduationCap className="h-4 w-4" />Enséñale al bot</p>
      <p className="text-xs text-muted-foreground">Marca en la transcripción lo que pidió el cliente y elige el producto.</p>
      <Input value={phrase} maxLength={80} onChange={(event) => setPhrase(event.target.value)} placeholder="Ej. una de pastor" className="rounded-xl" />
      <div className="flex flex-col gap-2 sm:flex-row">
        <Select value={productId} onValueChange={setProductId}>
          <SelectTrigger className="rounded-xl sm:flex-1"><SelectValue placeholder="¿Qué producto es?" /></SelectTrigger>
          <SelectContent>{products.map((product) => <SelectItem key={product.id} value={product.id}>{product.name}</SelectItem>)}</SelectContent>
        </Select>
        <Button className="rounded-xl" disabled={isSaving || !phrase.trim() || !productId} onClick={() => void save()}>
          {isSaving ? "Guardando..." : "Guardar"}
        </Button>
      </div>
    </div>
  )
}
