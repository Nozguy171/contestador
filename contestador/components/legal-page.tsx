import Link from "next/link"

/** Contenedor de las páginas legales. Los textos entre [CORCHETES] los llena el titular antes de publicar. */
export function LegalPage({ title, updated, children }: { title: string; updated: string; children: React.ReactNode }) {
  return (
    <main className="mx-auto max-w-2xl px-4 py-10 text-sm leading-6 text-foreground">
      <Link href="/" className="text-xs text-muted-foreground hover:text-foreground">Contestador</Link>
      <h1 className="mt-2 text-2xl font-semibold tracking-tight">{title}</h1>
      <p className="mt-1 text-xs text-muted-foreground">Última actualización: {updated}</p>
      <div className="mt-6 space-y-4 [&_h2]:pt-2 [&_h2]:text-base [&_h2]:font-semibold [&_li]:ml-5 [&_li]:list-disc">{children}</div>
      <nav className="mt-10 flex gap-4 text-xs text-muted-foreground">
        <Link href="/privacidad" className="hover:text-foreground">Aviso de privacidad</Link>
        <Link href="/terminos" className="hover:text-foreground">Términos</Link>
      </nav>
    </main>
  )
}
