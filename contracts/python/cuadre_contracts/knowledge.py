"""Contrato 4 · Base de conocimiento del chatbot: PUT {AGENTS_BASE_URL}/v1/knowledge.

El administrador mantiene en cuadre-web los documentos que consulta el chatbot (ayuda de la app y fuentes oficiales,
SPEC-W-015). Cada vez que publica o retira uno, la web envía aquí la **instantánea completa de lo publicado**:

  * Es un reemplazo total. Una instantánea sin documentos vacía la base de conocimiento del agente.
  * `revision` crece en cada publicación o retirada. Repetir la misma revisión no cambia nada (idempotente).
  * Si llega una revisión **menor** que la ya aplicada, el agente no la aplica y responde 409 (`AgentError`,
    `invalid_request`): otra sincronización más reciente la ha superado.

Autenticación y cabeceras: las de C1 y C2 (`Authorization: Bearer <AGENTS_API_KEY>`). No lleva `X-User-Token`: no es
una petición de ninguna persona. El texto lo escribe el administrador y no contiene datos personales; aun así, el
agente no lo registra en trazas (ni el texto, ni los títulos, ni las URLs).

Reglas que la web garantiza antes de enviar y que este esquema no repite: los `id` no se repiten; un documento
`official` lleva `publisher`, `url` (https) y `valid_as_of`; uno `app_help` no lleva `publisher` ni `url`.
"""

from datetime import date
from enum import StrEnum
from uuid import UUID

from pydantic import Field, HttpUrl

from .common import ContractModel, ResponseModel

MAX_DOCUMENTS = 200  # El tope de documentos publicados de la web (SPEC-W-015 D-05).


class KnowledgeKind(StrEnum):
    app_help = "app_help"
    official = "official"


class KnowledgeDocument(ContractModel):
    id: UUID = Field(description="Identifica el documento a lo largo de sus versiones (el `document_key` de la web).")
    version: int = Field(ge=1, description="Versión publicada de ese documento.")
    kind: KnowledgeKind = Field(
        description="`app_help`: ayuda de la app (sin organismo ni URL). `official`: fuente oficial (AEAT, BOE u otro)."
    )
    title: str = Field(min_length=1, max_length=200)
    publisher: str | None = Field(default=None, max_length=120, description="Organismo emisor. Solo en `official`.")
    url: HttpUrl | None = Field(
        default=None, description="Enlace https a la fuente (hasta 500 caracteres). Solo en `official`."
    )
    valid_as_of: date | None = Field(
        default=None, description="Fecha de vigencia del documento. Es la que se cita como `valid_as_of` en C2."
    )
    body: str = Field(min_length=1, max_length=50_000, description="Texto plano. Nunca HTML ni Markdown.")


class KnowledgeSnapshot(ContractModel):
    revision: int = Field(ge=0, description="Revisión de la base de conocimiento de la web. Crece en cada cambio.")
    documents: list[KnowledgeDocument] = Field(
        max_length=MAX_DOCUMENTS, description="Todos los documentos publicados; reemplaza lo que el agente tuviera."
    )


class KnowledgeAck(ResponseModel):
    revision: int = Field(ge=0, description="La revisión aplicada: debe ser la enviada.")
    documents: int = Field(ge=0, description="Cuántos documentos tiene ahora el agente: debe ser los enviados.")
