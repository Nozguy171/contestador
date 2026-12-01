"use client"

import { useEffect, useState } from "react"
import { DashboardLayout } from "@/components/dashboard/dashboard-layout"
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Label } from "@/components/ui/label"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Switch } from "@/components/ui/switch"
import { Textarea } from "@/components/ui/textarea"
import {
  getBotConfig,
  getBusinessSettings,
  getCurrentBusiness,
  getVoicePreview,
  updateBotConfig,
  updateBusinessSettings,
  updateCurrentBusiness,
} from "@/lib/api"
import type { BotConfig } from "@/lib/types"
import { Bot, CheckCircle2, Clock, MessageSquare, Play, Save, Settings2 } from "lucide-react"

const voiceOptions = [
  ["Zephyr", "Brillante"], ["Puck", "Animada"], ["Charon", "Informativa"], ["Kore", "Firme"],
  ["Fenrir", "Entusiasta"], ["Leda", "Joven"], ["Orus", "Firme"], ["Aoede", "Aireada"],
  ["Callirrhoe", "Relajada"], ["Autonoe", "Brillante"], ["Enceladus", "Aireada"], ["Iapetus", "Clara"],
  ["Umbriel", "Relajada"], ["Algieba", "Suave"], ["Despina", "Suave"], ["Erinome", "Clara"],
  ["Algenib", "Grave"], ["Rasalgethi", "Informativa"], ["Laomedeia", "Animada"], ["Achernar", "Suave"],
  ["Alnilam", "Firme"], ["Schedar", "Grave"], ["Gacrux", "Madura"], ["Pulcherrima", "Adulta"],
  ["Achird", "Amigable"], ["Zubenelgenubi", "Casual"], ["Vindemiatrix", "Amigable"], ["Sadachbia", "Animada"],
  ["Sadaltager", "Conocedora"], ["Sulafat", "Cálida"],
] as const

const defaultConfig: BotConfig = {
  welcomeMessage: "",
  afterHoursMessage: "",
  fallbackMessage: "",
  confirmationRequired: true,
  retryCount: 2,
  unavailableBehavior: "suggest_alternative",
  canSuggestAlternatives: true,
  tone: "friendly",
  specialInstructions: "",
}

export default function BotConfigPage() {
  const [config, setConfig] = useState<BotConfig>(defaultConfig)
  const [voiceEnabled, setVoiceEnabled] = useState(true)
  const [voiceName, setVoiceName] = useState("Iapetus")
  const [twilioNumber, setTwilioNumber] = useState("")
  const [transferNumber, setTransferNumber] = useState("")
  const [isLoading, setIsLoading] = useState(true)
  const [isSaving, setIsSaving] = useState(false)
  const [isPreviewing, setIsPreviewing] = useState(false)
  const [errorMessage, setErrorMessage] = useState("")
  const [successMessage, setSuccessMessage] = useState("")

  useEffect(() => {
    async function load() {
      try {
        setErrorMessage("")
        const [botConfig, settings, business] = await Promise.all([
          getBotConfig(),
          getBusinessSettings(),
          getCurrentBusiness(),
        ])
        setConfig(botConfig)
        setVoiceEnabled(settings.voice_enabled)
        setVoiceName(settings.voice_name || "Iapetus")
        setTwilioNumber(business.twilio_phone_number ?? "")
        setTransferNumber(business.human_transfer_number ?? "")
      } catch (error) {
        setErrorMessage(error instanceof Error ? error.message : "No se pudo cargar el asistente.")
      } finally {
        setIsLoading(false)
      }
    }
    void load()
  }, [])

  async function save() {
    try {
      setIsSaving(true)
      setErrorMessage("")
      const [updated] = await Promise.all([
        updateBotConfig({ ...config, confirmationRequired: true }),
        updateBusinessSettings({ voice_enabled: voiceEnabled, voice_name: voiceName }),
        // El número del asistente lo asigna el administrador; aquí solo se guarda el de transferencia.
        updateCurrentBusiness({ human_transfer_number: transferNumber.trim() || null }),
      ])
      setConfig(updated)
      setSuccessMessage("Asistente actualizado.")
      window.setTimeout(() => setSuccessMessage(""), 2500)
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : "No se pudo guardar el asistente.")
    } finally {
      setIsSaving(false)
    }
  }

  async function previewVoice() {
    try {
      setIsPreviewing(true)
      setErrorMessage("")
      const blob = await getVoicePreview(voiceName)
      const url = URL.createObjectURL(blob)
      const audio = new Audio(url)
      audio.onended = () => URL.revokeObjectURL(url)
      audio.onerror = () => URL.revokeObjectURL(url)
      await audio.play()
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : "No se pudo reproducir el preview.")
    } finally {
      setIsPreviewing(false)
    }
  }

  return (
    <DashboardLayout>
      <div className="space-y-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">Asistente de llamadas</h1>
            <p className="text-sm text-muted-foreground">Cómo contesta el teléfono de tu negocio.</p>
          </div>
          <Button className="rounded-xl" disabled={isLoading || isSaving} onClick={() => void save()}>
            <Save className="mr-2 h-4 w-4" />{isSaving ? "Guardando..." : "Guardar"}
          </Button>
        </div>

        {errorMessage ? <Card className="border-destructive/25 bg-destructive/10"><CardContent className="py-4 text-sm text-destructive">{errorMessage}</CardContent></Card> : null}
        {successMessage ? <Card className="border-success/25 bg-success/10"><CardContent className="flex items-center gap-2 py-4 text-sm text-success"><CheckCircle2 className="h-4 w-4" />{successMessage}</CardContent></Card> : null}

        <Card className={voiceEnabled ? "border-success/25" : "border-border"}>
          <CardContent className="flex flex-col gap-4 p-5 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-start gap-3">
              <div className="rounded-xl bg-highlight/10 p-2.5"><Bot className="h-5 w-5 text-highlight" /></div>
              <div><p className="font-semibold">Contestar llamadas</p><p className="text-sm text-muted-foreground">Si lo apagas, el número deja de contestar. Punto de venta, cocina e inventario siguen funcionando.</p></div>
            </div>
            <div className="flex shrink-0 items-center gap-3"><Badge variant={voiceEnabled ? "default" : "secondary"}>{voiceEnabled ? "Activo" : "Desactivado"}</Badge><Switch aria-label="Activar asistente de llamadas" checked={voiceEnabled} onCheckedChange={setVoiceEnabled} /></div>
          </CardContent>
        </Card>

        {!isLoading && voiceEnabled ? (
          <div className="grid items-start gap-6 lg:grid-cols-2">
            <Card className="lg:col-span-2">
              <CardHeader><CardTitle className="text-base">Teléfono</CardTitle></CardHeader>
              <CardContent className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-2"><Label>Número del asistente</Label><p className="rounded-xl border border-border bg-secondary/40 px-3 py-2 text-sm font-medium">{twilioNumber || "Aún sin asignar"}</p></div>
                <div className="space-y-2"><Label htmlFor="bot-transfer-number">Pasar la llamada a una persona</Label><Input id="bot-transfer-number" type="tel" value={transferNumber} onChange={(event) => setTransferNumber(event.target.value)} placeholder="+526861234567" /></div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader><CardTitle className="flex items-center gap-2 text-base"><MessageSquare className="h-5 w-5 text-info" />Saludo</CardTitle><CardDescription>Si lo dejas vacío, se usa un saludo automático con el nombre del negocio.</CardDescription></CardHeader>
              <CardContent><Textarea value={config.welcomeMessage} onChange={(event) => setConfig({ ...config, welcomeMessage: event.target.value })} placeholder="Gracias por llamar..." className="min-h-32 rounded-xl" /></CardContent>
            </Card>

            <Card>
              <CardHeader><CardTitle className="flex items-center gap-2 text-base"><Clock className="h-5 w-5 text-warning" />Mensaje fuera de horario</CardTitle><CardDescription>Lo que dice el asistente cuando llaman con el negocio cerrado.</CardDescription></CardHeader>
              <CardContent><Textarea value={config.afterHoursMessage} onChange={(event) => setConfig({ ...config, afterHoursMessage: event.target.value })} placeholder="Ahorita estamos cerrados; abrimos mañana a la 1 de la tarde." className="min-h-32 rounded-xl" /></CardContent>
            </Card>

            <Card>
              <CardHeader><CardTitle className="flex items-center gap-2 text-base"><Play className="h-5 w-5 text-highlight" />Voz del asistente</CardTitle><CardDescription>Escúchala antes de guardarla.</CardDescription></CardHeader>
              <CardContent className="space-y-3">
                <div className="flex flex-col gap-3 sm:flex-row">
                  <Select value={voiceName} onValueChange={setVoiceName}>
                    <SelectTrigger className="rounded-xl"><SelectValue /></SelectTrigger>
                    <SelectContent>{voiceOptions.map(([value, description]) => <SelectItem key={value} value={value}>{value} — {description}</SelectItem>)}</SelectContent>
                  </Select>
                  <Button type="button" variant="outline" className="shrink-0 rounded-xl" disabled={isPreviewing} onClick={() => void previewVoice()}>
                    <Play className="mr-2 h-4 w-4" />{isPreviewing ? "Reproduciendo..." : "Probar voz"}
                  </Button>
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader><CardTitle className="flex items-center gap-2 text-base"><Bot className="h-5 w-5 text-highlight" />Estilo de conversación</CardTitle></CardHeader>
              <CardContent className="space-y-4">
                <div className="space-y-2"><Label>Tono</Label><Select value={config.tone} onValueChange={(value) => setConfig({ ...config, tone: value as BotConfig["tone"] })}><SelectTrigger className="rounded-xl"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="formal">Formal</SelectItem><SelectItem value="friendly">Amigable</SelectItem><SelectItem value="casual">Casual</SelectItem></SelectContent></Select></div>
                <p className="rounded-xl bg-secondary/50 p-4 text-sm">{config.tone === "formal" ? "Buenas tardes. ¿En qué puedo ayudarle con su pedido?" : config.tone === "casual" ? "¡Qué onda! ¿Qué vas a pedir hoy?" : "Hola, gracias por llamar. ¿Qué te ayudo a pedir hoy?"}</p>
              </CardContent>
            </Card>

            <Card className="lg:col-span-2">
              <CardContent className="p-0">
                <Accordion type="single" collapsible>
                  <AccordionItem value="advanced" className="border-0 px-5"><AccordionTrigger className="py-5"><span className="flex items-center gap-2"><Settings2 className="h-5 w-5 text-muted-foreground" />Instrucciones avanzadas (opcional)</span></AccordionTrigger><AccordionContent className="pb-5"><Textarea value={config.specialInstructions} onChange={(event) => setConfig({ ...config, specialInstructions: event.target.value })} placeholder="Ej. No ofrecer salsa extra los domingos." className="min-h-32 rounded-xl" /><p className="mt-2 text-xs text-muted-foreground">Úsalas sólo para excepciones; menú, precios y disponibilidad se configuran en sus propias secciones.</p></AccordionContent></AccordionItem>
                </Accordion>
              </CardContent>
            </Card>
          </div>
        ) : null}
      </div>
    </DashboardLayout>
  )
}
