import Link from "next/link";

// Dentro del layout de la aplicación: un documento que no existe o que ya se descartó.
export default function KbDocumentNotFound() {
  return (
    <section aria-labelledby="no-encontrado" className="grid max-w-[70ch] gap-3">
      <h1 id="no-encontrado">No encontramos ese documento</h1>
      <p className="text-ink-soft">Puede que la dirección no sea correcta o que el borrador ya se haya descartado.</p>
      <p>
        <Link href="/admin/conocimiento" className="font-semibold text-action underline underline-offset-2 hover:text-action-hover">
          Volver a la base de conocimiento
        </Link>
      </p>
    </section>
  );
}
