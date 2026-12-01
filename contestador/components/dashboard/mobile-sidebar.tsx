"use client"

import { useEffect, useState } from "react"
import Link from "next/link"
import { usePathname } from "next/navigation"
import { cn } from "@/lib/utils"
import { isPlatformAdmin } from "@/lib/api"
import {
  Gauge,
  LayoutDashboard,
  Phone,
  UtensilsCrossed,
  Settings2,
  Building2,
  Users,
  Bot,
  FileText,
  ShoppingCart,
  ChefHat,
  Boxes,
  BrainCircuit,
  Tags,
  ShieldCheck,
  Wallet,
} from "lucide-react"
import { SheetClose } from "@/components/ui/sheet"

const navigation = [
  { name: "Inicio", href: "/", icon: LayoutDashboard },
  { name: "Punto de venta", href: "/pos", icon: ShoppingCart },
  { name: "Pantalla de cocina", href: "/kds", icon: ChefHat },
  { name: "Pedidos", href: "/orders", icon: Phone },
  { name: "Corte de caja", href: "/corte", icon: Wallet },
  { name: "Gestión de menú", href: "/menu", icon: UtensilsCrossed },
  { name: "Inventario", href: "/inventory", icon: Boxes },
  { name: "Promociones", href: "/promotions", icon: Tags },
  { name: "Recomendaciones", href: "/insights", icon: BrainCircuit },
  { name: "Venta y entrega", href: "/rules", icon: Settings2 },
  { name: "Información del negocio", href: "/business", icon: Building2 },
  { name: "Historial de clientes", href: "/customers", icon: Users },
  { name: "Asistente de llamadas", href: "/bot", icon: Bot },
  { name: "Registro de llamadas", href: "/logs", icon: FileText },
  { name: "Consumo", href: "/usage", icon: Gauge },
]

export function MobileSidebar() {
  const pathname = usePathname()
  const [isAdmin, setIsAdmin] = useState(false)
  useEffect(() => setIsAdmin(isPlatformAdmin()), [])
  const items = isAdmin ? [...navigation, { name: "Administración", href: "/admin", icon: ShieldCheck }] : navigation

  return (
    <div className="flex h-full flex-col bg-sidebar">
      <div className="flex h-16 items-center border-b border-sidebar-border px-4">
        <Link href="/" className="flex items-center gap-2">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-brand shadow-sm">
            <Phone className="h-5 w-5 text-brand-foreground" />
          </div>
          <div className="flex flex-col">
            <span className="text-sm font-semibold text-sidebar-foreground">Contestador</span>
            <span className="text-xs text-muted-foreground">Panel de control</span>
          </div>
        </Link>
      </div>

      <nav className="flex-1 space-y-1 p-3 overflow-y-auto">
        {items.map((item) => {
          const isActive = pathname === item.href || 
            (item.href !== "/" && pathname.startsWith(item.href))
          
          return (
            <SheetClose key={item.name} asChild>
              <Link
                href={item.href}
                className={cn(
                  "flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-all duration-200",
                  isActive
                    ? "bg-sidebar-accent text-sidebar-foreground"
                    : "text-muted-foreground hover:bg-sidebar-accent/50 hover:text-sidebar-foreground"
                )}
              >
                <item.icon className={cn("h-5 w-5 shrink-0", isActive && "text-sidebar-primary")} />
                <span>{item.name}</span>
              </Link>
            </SheetClose>
          )
        })}
      </nav>
    </div>
  )
}
