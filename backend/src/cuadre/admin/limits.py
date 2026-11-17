"""Constantes de la administración (SPEC-W-015 §5.1 y §5.3). Sin lógica."""

ACCOUNTS_PAGE = 50  # cuentas por página (D-01)
ACTIVITY_PAGE = 50  # eventos de actividad por página
SEARCH_MAX = 100  # caracteres de la búsqueda por correo
KB_LIST_MAX = 200  # filas de la lista de documentos (D-15)

MAX_PUBLISHED = 200  # documentos publicados a la vez (D-05)
TITLE_MAX = 200
BODY_MAX = 50_000
PUBLISHER_MAX = 120
URL_MAX = 500

ROLES = ("usuario", "gestor", "admin")
ACCOUNT_STATUSES = ("active", "suspended")
KINDS = ("app_help", "official")
KB_STATUSES = ("draft", "published", "retired")
