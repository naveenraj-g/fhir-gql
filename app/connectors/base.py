"""
The connector interface — the one seam between this gateway's GraphQL
resolvers (app.gql.fhir.resource) and whatever system actually stores
the data.

Why this exists: a resolver is written against four HTTP-shaped verbs —
but nothing about it actually depends on the *backend* being our own
fhir-server. It just needs something that can POST/GET/PATCH/DELETE a path
and hand back a dict, inject actor identity, and translate a non-2xx
response into an HTTPException. `Connector` names that contract explicitly,
so a resolver can ask for "a connector" rather than "our own fhir-server
client" — any system satisfying this Protocol is a legal caller, not just
the one concrete implementation we have today.

Today there are two connectors: app.connectors.internal.InternalConnector,
representing *this* application (our own fhir-server), and
app.connectors.medplum.MedplumConnector. Which connector is active is a
config choice — see app.connectors.registry and configs/config.yaml's
`connectors.active` — not something any resolver ever needs to know about.

Adding a second connector (e.g. for Epic, or any other FHIR-R4-shaped
EMR/EHR) means: write a class satisfying this Protocol, register it in
app.connectors.registry.CONNECTORS, and set connectors.active — no change
to any resolver. Each connector owns its own URL/path conventions
internally (a real FHIR server's canonical REST paths look nothing like
fhir-server's own `/organizations`-style routes), so the `path` a resolver
passes in (via its ResourceWireTranslator, see below) is only ever
meaningful to *that* connector — nothing above this interface should
assume a specific URL shape.

A `Protocol`, not an ABC: structural typing means InternalConnector
doesn't need to inherit from this class at all (and doesn't) — it just
needs to have these methods with these signatures. That keeps the concrete
connector free to also expose extra, connector-specific methods (as
InternalConnector does for its own error-detail extraction) without this
interface caring.
"""

from typing import Protocol

from app.auth.models import AuthUser


class Connector(Protocol):
    """Structural interface every connector must satisfy. See module
    docstring for the full rationale."""

    async def post(
        self,
        path: str,
        data: dict,
        actor: AuthUser,
        accept: str | None = None,
        inject_audit: bool = True,
    ) -> dict:
        """Create a resource at `path`."""
        ...

    async def get(
        self,
        path: str,
        params: dict | None = None,
        accept: str | None = None,
        actor: AuthUser | None = None,
    ) -> dict:
        """Read a resource or collection at `path`."""
        ...

    async def patch(
        self,
        path: str,
        data: dict | list[dict],
        actor: AuthUser,
        accept: str | None = None,
        inject_audit: bool = True,
    ) -> dict:
        """Partially update the resource at `path`. `data` is whatever
        shape this connector's own PATCH convention needs — a plain
        partial-fields dict (fhir-server's InternalConnector) or an RFC
        6902 JSON Patch array (MedplumConnector) — see each connector's
        own translator's `to_wire_patch()`."""
        ...

    async def delete(self, path: str, actor: AuthUser | None = None) -> None:
        """Delete the resource at `path`."""
        ...

    async def aclose(self) -> None:
        """Release the connector's underlying connection pool at shutdown."""
        ...


class ResourceWireTranslator(Protocol):
    """
    One connector's read/write wire conventions for one resource's canonical FHIR R4 shape.

    Structural, same spirit as `Connector` above: each connector implements this with its own
    class rather than inheriting from it. Which translator applies is resolved by
    app.connectors.translator_registry.translator_for(), keyed off the same `connectors.active`
    config value as `Connector` itself.

    The backends speak FHIR R4 JSON in both directions and FHIR R4 search, so `from_wire()` and
    `to_wire_create()` are pass-throughs and `search_params()` delegates to
    app.connectors.fhir_search. What differs per connector is the URL paths and PATCH:
    fhir-server takes a plain merge-patch body, Medplum an RFC 6902 JSON Patch array.
    """

    #: Accept header to request FHIR R4 shape from this backend, or None if the backend only
    #: ever speaks FHIR (nothing to negotiate).
    accept: str | None

    def item_path(self, resource_id: str) -> str:
        """Path for GET-by-id/PATCH/DELETE, in this backend's own convention."""
        ...

    def list_path(self) -> str:
        """Path for GET-collection (search) and POST-create."""
        ...

    def search_params(self, **search) -> dict[str, list[str]]:
        """FHIR R4 search arguments (see app.connectors.fhir_search.build_search_params) ->
        this backend's query parameters, as `{name: [value, ...]}` (a repeated name ANDs)."""
        ...

    def from_wire(self, raw: dict) -> dict:
        """This backend's raw response -> a canonical FHIR resource or Bundle."""
        ...

    def to_wire_create(self, data: dict) -> dict:
        """A canonical FHIR document -> this backend's POST-create body."""
        ...

    def to_wire_patch(self, data: dict) -> dict | list[dict]:
        """The supplied top-level elements -> this backend's PATCH body."""
        ...
