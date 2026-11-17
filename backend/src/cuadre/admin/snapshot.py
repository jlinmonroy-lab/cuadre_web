"""La instantánea que se envía al agente (SPEC-W-015 §5.4, contrato C4). Python puro y sin Pydantic: devuelve diccionarios que el servicio valida
con `KnowledgeSnapshot`.

Solo entran los documentos publicados (el que llama ya los filtra) y salen ordenados por `id` (el `document_key`), de modo que dos envíos de la
misma revisión llevan exactamente lo mismo.
"""

from collections.abc import Iterable, Mapping
from datetime import date
from typing import Any


def build_snapshot(revision: int, rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """`{revision, documents[]}` con los campos del contrato; `valid_as_of` como texto ISO y los opcionales como `None`."""
    documents = [
        {
            "id": str(row["document_key"]),
            "version": row["version"],
            "kind": row["kind"],
            "title": row["title"],
            "publisher": row["publisher"],
            "url": row["url"],
            "valid_as_of": row["valid_as_of"].isoformat() if isinstance(row["valid_as_of"], date) else None,
            "body": row["body"],
        }
        for row in rows
    ]
    documents.sort(key=lambda document: document["id"])
    return {"revision": revision, "documents": documents}
