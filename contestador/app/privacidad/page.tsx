import type { Metadata } from "next"
import { LegalPage } from "@/components/legal-page"

export const metadata: Metadata = { title: "Aviso de privacidad · Contestador" }

export default function PrivacyPage() {
  return (
    <LegalPage title="Aviso de privacidad" updated="1 de diciembre de 2026">
      <p>
        Este aviso se emite conforme a la Ley Federal de Protección de Datos Personales en Posesión de los Particulares
        (LFPDPPP), su Reglamento y los Lineamientos del Aviso de Privacidad.
      </p>

      <h2>1. Responsable</h2>
      <p>
        <strong>[RAZÓN SOCIAL O NOMBRE DEL TITULAR]</strong> (“Contestador”), con domicilio en <strong>[DOMICILIO COMPLETO]</strong>,
        es responsable del uso y protección de los datos personales que se tratan a través del servicio Contestador.
      </p>
      <p>
        Cuando un restaurante usa Contestador para atender sus llamadas, ese restaurante es el responsable de los datos de sus
        clientes y Contestador actúa como encargado: los trata solo por cuenta del restaurante y según sus instrucciones.
      </p>

      <h2>2. Datos que tratamos</h2>
      <ul>
        <li>De los dueños y su personal: nombre, correo electrónico, teléfono, datos del negocio y de acceso al panel.</li>
        <li>De quienes llaman al restaurante: número telefónico, nombre que proporcionen, dirección de entrega y referencias, pedido y forma de pago.</li>
        <li>La voz y la transcripción de la llamada.</li>
      </ul>
      <p>No tratamos datos personales sensibles. No guardamos números de tarjeta.</p>

      <h2>3. Llamadas atendidas por inteligencia artificial</h2>
      <p>
        Las llamadas al restaurante pueden ser atendidas por un asistente automático de inteligencia artificial. El audio se
        procesa en tiempo real para entender el pedido y se guarda una transcripción escrita de la conversación. Usamos
        proveedores de telefonía y de procesamiento de voz que tratan el audio solo para prestar el servicio.
      </p>

      <h2>4. Finalidades</h2>
      <p>Finalidades necesarias para el servicio:</p>
      <ul>
        <li>Atender la llamada, tomar el pedido y enviarlo al restaurante.</li>
        <li>Entregar el pedido en el domicilio indicado y cobrarlo.</li>
        <li>Dar acceso al panel, soporte y facturación a los restaurantes.</li>
        <li>Revisar transcripciones para corregir errores y mejorar la atención del restaurante.</li>
      </ul>
      <p>Finalidades no necesarias (puedes negarte en cualquier momento escribiendo al contacto de abajo):</p>
      <ul>
        <li>Enviar promociones del restaurante.</li>
        <li>Generar estadísticas de ventas agregadas.</li>
      </ul>

      <h2>5. Transferencias</h2>
      <p>
        Compartimos datos con proveedores que nos ayudan a prestar el servicio (telefonía, procesamiento de voz e
        infraestructura en la nube), quienes pueden estar fuera de México y están obligados a protegerlos. Fuera de esos
        casos, solo compartimos datos cuando lo exija una autoridad competente.
      </p>

      <h2>6. Derechos ARCO y revocación del consentimiento</h2>
      <p>
        Puedes solicitar el Acceso, Rectificación, Cancelación u Oposición de tus datos, revocar tu consentimiento o limitar su
        uso enviando un correo a <strong>[CORREO DE PRIVACIDAD]</strong> con tu nombre, el teléfono o correo con el que te
        identificamos, una copia de tu identificación y la descripción de lo que pides. Responderemos en un máximo de 20 días
        hábiles y, si procede, lo haremos efectivo dentro de los 15 días hábiles siguientes.
      </p>
      <p>Si eres cliente de un restaurante, también puedes dirigir tu solicitud directamente a ese restaurante.</p>

      <h2>7. Conservación</h2>
      <p>
        Conservamos pedidos y transcripciones mientras el restaurante tenga su cuenta activa o lo exija la ley. Después se
        eliminan o se anonimizan.
      </p>

      <h2>8. Cambios a este aviso</h2>
      <p>Publicaremos cualquier cambio en esta misma página.</p>

      <h2>9. Contacto</h2>
      <p>
        <strong>[NOMBRE DEL RESPONSABLE DE DATOS]</strong> · <strong>[CORREO DE PRIVACIDAD]</strong> · <strong>[TELÉFONO]</strong>
      </p>
      <p>Si consideras que tu derecho a la protección de datos fue vulnerado, puedes acudir a la autoridad competente en la materia.</p>
    </LegalPage>
  )
}
