import { Button } from "@/components/ui/button"
import { Navigation } from "lucide-react"

// The address is what the customer dictated; the driver's own Google Maps / Waze resolves it, so no paid geocoding.
function mapQuery(address: string) {
  return address.split(". Referencias:")[0].trim()
}

export function AddressMap({ address }: { address: string }) {
  const query = encodeURIComponent(mapQuery(address))
  return (
    <div className="space-y-2">
      <iframe
        title="Mapa de la dirección de entrega"
        src={`https://maps.google.com/maps?q=${query}&z=16&output=embed`}
        className="h-48 w-full rounded-xl border border-border"
        loading="lazy"
        referrerPolicy="no-referrer-when-downgrade"
      />
      <div className="grid grid-cols-2 gap-2">
        <Button asChild variant="outline" className="h-11 rounded-xl">
          <a href={`https://www.google.com/maps/search/?api=1&query=${query}`} target="_blank" rel="noreferrer">
            <Navigation className="h-4 w-4" />Google Maps
          </a>
        </Button>
        <Button asChild variant="outline" className="h-11 rounded-xl">
          <a href={`https://waze.com/ul?q=${query}&navigate=yes`} target="_blank" rel="noreferrer">
            <Navigation className="h-4 w-4" />Waze
          </a>
        </Button>
      </div>
    </div>
  )
}
