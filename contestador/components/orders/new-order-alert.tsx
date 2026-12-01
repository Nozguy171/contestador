"use client"

import { useEffect, useRef, useState } from "react"
import { Bell, BellRing, Volume2, VolumeX } from "lucide-react"
import { Button } from "@/components/ui/button"
import type { Order } from "@/lib/types"

const MUTE_KEY = "contestador_alert_muted"
const RING_EVERY_MS = 3000

function readMuted() {
  try {
    return localStorage.getItem(MUTE_KEY) === "1"
  } catch {
    return false
  }
}

function saveMuted(muted: boolean) {
  try {
    localStorage.setItem(MUTE_KEY, muted ? "1" : "0")
  } catch {
    // Sin almacenamiento solo se pierde la preferencia al recargar.
  }
}

function ring(context: AudioContext) {
  const start = context.currentTime
  // Dos tonos cortos, tipo timbre de mostrador.
  ;[880, 1320].forEach((frequency, index) => {
    const oscillator = context.createOscillator()
    const gain = context.createGain()
    const at = start + index * 0.22
    oscillator.type = "triangle"
    oscillator.frequency.value = frequency
    gain.gain.setValueAtTime(0.0001, at)
    gain.gain.exponentialRampToValueAtTime(0.5, at + 0.02)
    gain.gain.exponentialRampToValueAtTime(0.0001, at + 0.2)
    oscillator.connect(gain).connect(context.destination)
    oscillator.start(at)
    oscillator.stop(at + 0.21)
  })
}

/** Suena y avisa mientras haya pedidos "por confirmar". */
export function NewOrderAlert({ orders }: { orders: Order[] }) {
  const pending = orders.filter((order) => order.status === "new")
  const [muted, setMuted] = useState(false)
  const [permission, setPermission] = useState<NotificationPermission | "unsupported">("unsupported")
  const [audioBlocked, setAudioBlocked] = useState(false)
  const contextRef = useRef<AudioContext | null>(null)
  const notifiedRef = useRef<Set<string>>(new Set())

  useEffect(() => {
    setMuted(readMuted())
    setPermission(typeof Notification === "undefined" ? "unsupported" : Notification.permission)
    function unlock() {
      if (!contextRef.current) contextRef.current = new AudioContext()
      void contextRef.current.resume().then(() => setAudioBlocked(false))
    }
    window.addEventListener("pointerdown", unlock)
    window.addEventListener("keydown", unlock)
    return () => {
      window.removeEventListener("pointerdown", unlock)
      window.removeEventListener("keydown", unlock)
      void contextRef.current?.close()
      contextRef.current = null
    }
  }, [])

  const hasPending = pending.length > 0

  useEffect(() => {
    if (!hasPending || muted) return
    function tick() {
      if (!contextRef.current) contextRef.current = new AudioContext()
      const context = contextRef.current
      if (context.state === "suspended") {
        // El navegador no deja sonar hasta que alguien toque la página.
        setAudioBlocked(true)
        void context.resume()
        return
      }
      ring(context)
    }
    tick()
    const timer = window.setInterval(tick, RING_EVERY_MS)
    return () => window.clearInterval(timer)
  }, [hasPending, muted])

  const pendingKey = pending.map((order) => order.id).join(",")
  useEffect(() => {
    if (permission !== "granted") return
    for (const order of pending) {
      if (notifiedRef.current.has(order.id)) continue
      notifiedRef.current.add(order.id)
      try {
        new Notification("Pedido nuevo", {
          body: `${order.customerName} · ${order.items.map((item) => `${item.quantity}× ${item.name}`).join(", ")}`,
          tag: `pedido-${order.id}`,
          requireInteraction: true,
        })
      } catch {
        // Algunos celulares solo permiten avisos desde una app instalada.
      }
    }
    // pendingKey resume la lista de pedidos pendientes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pendingKey, permission])

  function toggleMuted() {
    setMuted((current) => {
      saveMuted(!current)
      return !current
    })
  }

  async function askPermission() {
    if (typeof Notification === "undefined") return
    setPermission(await Notification.requestPermission())
  }

  return (
    <div
      className={`flex flex-wrap items-center gap-2 rounded-xl border px-3 py-2 ${hasPending ? "animate-pulse border-info/40 bg-info/10" : "border-border bg-background"}`}
      role={hasPending ? "alert" : undefined}
    >
      {hasPending ? (
        <p className="mr-auto flex items-center gap-2 text-sm font-semibold text-info">
          <BellRing className="h-4 w-4" />
          {pending.length === 1 ? "1 pedido por confirmar" : `${pending.length} pedidos por confirmar`}
        </p>
      ) : null}
      {hasPending && audioBlocked && !muted ? <span className="text-xs text-muted-foreground">Toca la pantalla para oír el aviso</span> : null}
      {permission === "default" ? (
        <Button size="sm" variant="outline" className="rounded-xl" onClick={() => void askPermission()}>
          <Bell className="mr-1 h-4 w-4" />Activar avisos
        </Button>
      ) : null}
      <Button size="sm" variant={muted ? "outline" : "ghost"} className="rounded-xl" onClick={toggleMuted} aria-pressed={muted}>
        {muted ? <VolumeX className="mr-1 h-4 w-4" /> : <Volume2 className="mr-1 h-4 w-4" />}
        {muted ? "Activar sonido" : "Silenciar"}
      </Button>
    </div>
  )
}
