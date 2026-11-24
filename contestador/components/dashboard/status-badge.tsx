import { cn } from "@/lib/utils"
import type { OrderStatus, CallLog } from "@/lib/types"
import { orderStatusMeta } from "@/lib/order-status"

const callStatusConfig: Record<CallLog["status"], { label: string; className: string }> = {
  completed: {
    label: "Completada",
    className: "bg-success/10 text-success border-success/25",
  },
  failed: {
    label: "Fallida",
    className: "bg-destructive/10 text-destructive border-destructive/25",
  },
  dropped: {
    label: "Interrumpida",
    className: "bg-warning/10 text-warning border-warning/25",
  },
  incomplete: {
    label: "Incompleta",
    className: "bg-muted text-muted-foreground border-border",
  },
}

interface StatusBadgeProps {
  status: OrderStatus
  size?: "sm" | "md"
}

export function StatusBadge({ status, size = "md" }: StatusBadgeProps) {
  const config = orderStatusMeta[status]
  
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border font-medium",
        config.className,
        size === "sm" ? "px-2 py-0.5 text-xs" : "px-2.5 py-1 text-xs"
      )}
    >
      {config.label}
    </span>
  )
}

interface CallStatusBadgeProps {
  status: CallLog["status"]
  size?: "sm" | "md"
}

export function CallStatusBadge({ status, size = "md" }: CallStatusBadgeProps) {
  const config = callStatusConfig[status]
  
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border font-medium",
        config.className,
        size === "sm" ? "px-2 py-0.5 text-xs" : "px-2.5 py-1 text-xs"
      )}
    >
      {config.label}
    </span>
  )
}
