import type { Metadata } from "next"
import Link from "next/link"
import { LegalPage } from "@/components/legal-page"

export const metadata: Metadata = { title: "Términos y condiciones · Contestador" }

export default function TermsPage() {
  return (
    <LegalPage title="Términos y condiciones" updated="1 de diciembre de 2026">
      <p>
        Estos términos regulan el uso de Contestador, servicio que presta <strong>[RAZÓN SOCIAL O NOMBRE DEL TITULAR]</strong>,
        con domicilio en <strong>[DOMICILIO COMPLETO]</strong> y RFC <strong>[RFC]</strong>. Al crear una cuenta los aceptas.
      </p>

      <h2>1. El servicio</h2>
      <p>
        Contestador atiende por teléfono a los clientes de tu negocio con un asistente de inteligencia artificial, toma sus
        pedidos y los muestra en tu panel. El asistente puede equivocarse; revisa cada pedido antes de prepararlo.
      </p>

      <h2>2. Tu cuenta</h2>
      <ul>
        <li>Eres responsable de lo que hagan las personas a quienes des acceso a tu panel.</li>
        <li>Mantén tu contraseña en secreto y avísanos si sospechas de un acceso indebido.</li>
        <li>La información de tu menú, precios, horarios y zonas de entrega es tu responsabilidad.</li>
      </ul>

      <h2>3. Datos de tus clientes</h2>
      <p>
        Tú eres responsable de los datos de tus clientes y Contestador los trata por tu cuenta, conforme al{" "}
        <Link href="/privacidad" className="underline underline-offset-2">aviso de privacidad</Link>. Debes informar a tus clientes
        que la llamada es atendida por un asistente automático y que se transcribe.
      </p>

      <h2>4. Pagos</h2>
      <p>
        Pagas la renta mensual y el consumo según el plan contratado: <strong>[PRECIOS Y FORMA DE PAGO]</strong>. Si un pago
        no se recibe, podemos suspender el servicio hasta regularizarlo.
      </p>

      <h2>5. Uso permitido</h2>
      <p>No uses Contestador para actividades ilícitas, para llamadas masivas no solicitadas ni para engañar a quien llama.</p>

      <h2>6. Disponibilidad y responsabilidad</h2>
      <p>
        Hacemos lo razonable para que el servicio funcione sin interrupciones, pero depende de proveedores de telefonía e
        internet. No respondemos por pedidos perdidos, mal tomados o ventas no realizadas más allá del monto pagado por el
        servicio en el último mes.
      </p>

      <h2>7. Cancelación</h2>
      <p>Puedes cancelar en cualquier momento escribiendo a <strong>[CORREO DE CONTACTO]</strong>. El mes en curso no es reembolsable.</p>

      <h2>8. Cambios</h2>
      <p>Si cambiamos estos términos te avisaremos por correo o en el panel antes de que entren en vigor.</p>

      <h2>9. Ley aplicable</h2>
      <p>
        Estos términos se rigen por las leyes de México. Cualquier controversia se resolverá ante los tribunales de{" "}
        <strong>[CIUDAD Y ESTADO]</strong>.
      </p>

      <h2>10. Contacto</h2>
      <p><strong>[CORREO DE CONTACTO]</strong> · <strong>[TELÉFONO]</strong></p>
    </LegalPage>
  )
}
