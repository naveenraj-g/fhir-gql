"""
Builds one resource's GraphQL queries and mutations from its catalog entry.

Why one builder
---------------
Every FHIR resource behaves the same way on this gateway: the same permission pattern, the same
read / search / create / update / delete calls on whichever connector is active, and types derived
from the same generated models. What differs is data - the resource's name, REST path and search
parameters - which lives in `app.schemas.fhir.resource_catalog`. So the resolvers are written once here
and instantiated per resource; a change to the behaviour applies to every resource at once.

For a resource `Observation` it produces:

* `getFhirObservation(id)`            read by id
* `searchFhirObservations(...)`       FHIR R4 search: matches, includes, total, paging, warnings
* `createFhirObservation(input)`      create
* `updateFhirObservation(id, input)`  merge-patch of the supplied top-level elements
* `deleteFhirObservation(id)`         delete

How dynamic resolvers work with Strawberry
------------------------------------------
Strawberry reads a field's arguments and return type from the resolver's signature. Each resolver
here takes `**kwargs` and is given an explicit `__signature__` (see `_signed`) listing the
arguments that resource actually has.
"""

import inspect
from dataclasses import dataclass
from typing import Annotated, Any

import strawberry
from fastapi import HTTPException, status
from strawberry.scalars import JSON

from app.connectors.translator_registry import translator_for
from app.core.config import settings
from app.gql.context import get_container
from app.gql.errors import translate_errors
from app.gql.fhir.fhir_types import (
    input_to_dict,
    input_type,
    output_type,
    patch_input_to_dict,
)
from app.gql.fhir.resource.extras import (
    EXTRAS,
    FhirUserLinkType,
    ResourceExtras,
    permission_name,
)
from app.gql.fhir.resource.search_args import (
    SearchArgument,
    filter_values,
    include_argument,
    keyword,
    search_arguments,
)
from app.gql.fhir.search import (
    CountArg,
    FhirBundleLinkType,
    IdArg,
    LastUpdatedArg,
    OffsetArg,
    ParamsArg,
    SortArg,
    TotalArg,
    bundle_links,
    run_fhir_search,
)
from app.gql.permissions import require_gql_permission
from app.schemas.fhir import resources as fhir_resources
from app.schemas.fhir.resource_spec import ResourceSpec

# Resource types whose plural would otherwise be identical to the singular, which would make the
# singular and plural GraphQL field names collide.
# `Media` is its own plural in English (and in fhir-server's `/media` path).
_PLURAL_OVERRIDES = {
    "MedicationKnowledge": "MedicationKnowledges",
    "Media": "MediaList",
}

# The `id` argument of the by-id operations.
_ResourceId = Annotated[str, strawberry.argument(description="FHIR resource id.")]


@dataclass(frozen=True)
class ResourceNames:
    """The spellings of one resource used in GraphQL names."""

    # `EpisodeOfCare`
    singular: str
    # `EpisodesOfCare` - taken from the REST path, which already pluralises correctly.
    plural: str

    @property
    def plural_attr(self) -> str:
        """The search result's match list: `episodesOfCare`."""
        return self.plural[:1].lower() + self.plural[1:]


def names_for(spec: ResourceSpec) -> ResourceNames:
    """The singular and plural GraphQL spellings of a resource."""
    plural = "".join(part.capitalize() for part in spec.path.strip("/").split("-"))
    plural = _PLURAL_OVERRIDES.get(spec.resource_type, plural)
    return ResourceNames(singular=spec.resource_type, plural=plural)


def _require_internal(spec: ResourceSpec) -> None:
    """
    The end-user link and `/me` are fhir-server features: no other backend has them (Medplum links
    a user to a record through its own ProjectMembership, which is not this route). On any other
    connector they would be calls the backend was never checked against, so say so plainly.
    """
    if settings.connectors.active != "internal":
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail=(
                f"Linking a user to a {spec.resource_type} (and the `searchMy...` query) is a "
                f"fhir-server feature; it is not supported on the "
                f"'{settings.connectors.active}' connector."
            ),
        )


def _user_link(spec: ResourceSpec, raw: dict) -> FhirUserLinkType:
    """fhir-server's `{<resource>_id, user_id}` answer -> the GraphQL link type."""
    return FhirUserLinkType(
        resource_id=str(raw[f"{spec.key}_id"]), user_id=raw.get("user_id")
    )


def _signed(function, parameters: list[inspect.Parameter], returns: Any):
    """
    Give a `(self, **kwargs)` resolver the signature Strawberry should see, wrapped in the shared
    error translation. `parameters` are the keyword arguments after `self` and `info`.
    """
    resolver = translate_errors(function)
    signature = [
        inspect.Parameter("self", inspect.Parameter.POSITIONAL_OR_KEYWORD),
        inspect.Parameter(
            "info",
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            annotation=strawberry.types.Info,
        ),
        *parameters,
    ]
    resolver.__signature__ = inspect.Signature(signature, return_annotation=returns)
    # Strawberry also consults __annotations__; keep the two in step.
    resolver.__annotations__ = {
        p.name: p.annotation
        for p in signature
        if p.annotation is not inspect.Parameter.empty
    } | {"return": returns}
    return resolver


# ── search result type ──────────────────────────────────────────────────────────────────────────


def _result_type(
    spec: ResourceSpec, names: ResourceNames, extras: ResourceExtras, out: type
) -> tuple[type, Any]:
    """
    The `Fhir<Resource>SearchResult` type and a function that fills it from a parsed searchset.

    The result reshapes a FHIR searchset Bundle for GraphQL: the matches typed, the included
    resources typed where the schema knows how, and everything else FHIR search returns.
    """
    # attribute name -> (annotation, description, searchset -> value)
    columns: dict[str, tuple[Any, str, Any]] = {
        "total": (
            int | None,
            (
                "Number of matches across all pages (included resources not counted). "
                "Null with `total: NONE`."
            ),
            lambda r: r.total,
        ),
        "matches": (
            list[out],
            f"The {names.plural} that matched, for this page.",
            lambda r: list(r.matches),
        ),
    }
    # The included resources of the resource's own type, plus any other typed ones. The GraphQL
    # field is `included<Plural>`; `include_<Type>` is only the internal attribute name.
    include_names: dict[str, str] = {}
    for resource_type in (spec.resource_type, *extras.typed_includes):
        model = getattr(fhir_resources, resource_type)
        plural = (
            names.plural if resource_type == spec.resource_type else f"{resource_type}s"
        )
        attr = f"include_{resource_type}"
        include_names[attr] = f"included{plural}"
        columns[attr] = (
            list[output_type(model)],
            f"{plural} added by `include`/`revinclude`.",
            # Bind the type now: a plain closure would see the loop's last value.
            lambda r, wanted=resource_type: [
                x for x in r.included if x.get("resourceType") == wanted
            ],
        )
    columns["included"] = (
        list[JSON],
        "Every resource added by `include`/`revinclude`, as raw FHIR R4 JSON (any resource type).",
        lambda r: r.included,
    )
    for extra in extras.fields:
        columns[extra.name] = (extra.annotation, extra.description, extra.value)
    columns["next_offset"] = (
        int | None,
        "`offset` of the next page, or null when this is the last page.",
        lambda r: r.next_offset,
    )
    columns["links"] = (
        list[FhirBundleLinkType],
        "Bundle.link: self (the search as the server applied it), first, previous, next, last.",
        bundle_links,
    )
    columns["warnings"] = (
        list[str],
        "Warnings from the server about this search, e.g. an unknown parameter that was ignored.",
        lambda r: r.warnings,
    )

    namespace: dict[str, Any] = {"__annotations__": {}, "__module__": __name__}
    for attr, (annotation, description, _) in columns.items():
        namespace["__annotations__"][attr] = annotation
        # `matches` is published under the resource's plural (`organizations`).
        gql_name = names.plural_attr if attr == "matches" else include_names.get(attr)
        namespace[attr] = strawberry.field(name=gql_name, description=description)
    result_name = f"Fhir{spec.resource_type}SearchResult"
    result = strawberry.type(
        type(result_name, (), namespace),
        description=(
            f"One page of a FHIR R4 {spec.resource_type} search (a searchset Bundle): the "
            f"matching {names.plural}, the resources added by `include`/`revinclude`, the total "
            "match count, paging, and any warnings about the search."
        ),
    )

    def build(searchset) -> Any:
        """Fill the result type from a parsed searchset."""
        return result(
            **{attr: value(searchset) for attr, (_, _, value) in columns.items()}
        )

    return result, build


# ── queries ─────────────────────────────────────────────────────────────────────────────────────


def _query_type(spec: ResourceSpec) -> type:
    """The Query mixin of one resource."""
    names = names_for(spec)
    extras = EXTRAS.get(spec.key, ResourceExtras())
    model = getattr(fhir_resources, spec.resource_type)
    out = output_type(model)
    arguments: list[SearchArgument] = search_arguments(spec, model)
    result_type, build_result = _result_type(spec, names, extras, out)

    async def read(self, info, **kwargs):
        """Read by id: GET /<Resource>/<id> on the active connector."""
        actor = require_gql_permission(info, permission_name(spec.key), "read")
        connector = get_container(info).core.fhir_client()
        translator = translator_for(spec)
        raw = await connector.get(
            translator.item_path(kwargs["id"]),
            accept=translator.accept,
            actor=actor,
        )
        # The output type reads the FHIR dict directly (see app.gql.fhir.fhir_types), so nothing is
        # validated on a read: a record lacking an element R4 requires still comes back.
        return translator.from_wire(raw)

    async def run(info, kwargs, **result_params):
        """One FHIR search from the typed arguments plus the result parameters."""
        filters = {
            "_id": kwargs.get("id"),
            "_lastUpdated": kwargs.get("last_updated"),
            **filter_values(arguments, kwargs),
        }
        return await run_fhir_search(
            info,
            resource=permission_name(spec.key),
            translator=translator_for(spec),
            filters=filters,
            params=kwargs.get("params"),
            offset=kwargs.get("offset", 0),
            sort=kwargs.get("sort"),
            **result_params,
        )

    async def search(self, info, **kwargs):
        """GET /<Resource>?... returning the whole searchset."""
        result = await run(
            info,
            kwargs,
            count=kwargs.get("count", 50),
            total=kwargs.get("total"),
            include=kwargs.get("include"),
            revinclude=kwargs.get("revinclude"),
        )
        return build_result(result)

    async def search_mine(self, info, **kwargs):
        """The same search over only the caller's own linked records: GET /<Resource>/me."""
        _require_internal(spec)
        result = await run(
            info,
            kwargs,
            count=kwargs.get("count", 50),
            total=kwargs.get("total"),
            include=kwargs.get("include"),
            revinclude=kwargs.get("revinclude"),
            path=translator_for(spec).me_path(),
        )
        return build_result(result)

    async def user_link(self, info, **kwargs):
        """GET /<Resource>/<id>/user: which end-user (if any) is linked to the record."""
        actor = require_gql_permission(info, permission_name(spec.key), "read")
        _require_internal(spec)
        connector = get_container(info).core.fhir_client()
        raw = await connector.get(
            translator_for(spec).user_link_path(kwargs["id"]), actor=actor
        )
        return _user_link(spec, raw)

    async def list_matches(self, info, **kwargs):
        """The same search, returning only the matches (`limit` is FHIR's `_count`)."""
        result = await run(info, kwargs, count=kwargs.get("limit", 50))
        return list(result.matches)

    # The arguments both search forms share.
    filters = [
        keyword("id", IdArg, None),
        keyword("last_updated", LastUpdatedArg, None),
        *(a.parameter for a in arguments),
        keyword("params", ParamsArg, None),
    ]
    paging = [keyword("offset", OffsetArg, 0), keyword("sort", SortArg, None)]

    fields: dict[str, Any] = {
        f"get_fhir_{spec.key}": strawberry.field(
            resolver=_signed(read, [keyword("id", _ResourceId)], out),
            name=f"getFhir{names.singular}",
            description=(
                f"Fetch a single {spec.resource_type} by its FHIR resource id, in genuine FHIR "
                f"R4 shape. Requires the `{permission_name(spec.key)}:read` permission."
            ),
        ),
        f"search_fhir_{spec.key}": strawberry.field(
            resolver=_signed(
                search,
                [
                    *filters,
                    keyword("count", CountArg, 50),
                    *paging,
                    keyword("total", TotalArg, None),
                    keyword("include", include_argument(spec, reverse=False), None),
                    keyword("revinclude", include_argument(spec, reverse=True), None),
                ],
                result_type,
            ),
            name=f"searchFhir{names.plural}",
            description=(
                f"FHIR R4 search over {names.plural} (https://www.hl7.org/fhir/R4/search.html), "
                "returning the whole result: the matches, `include`/`revinclude`d resources, "
                "the total match count, paging (`nextOffset`, links) and any warnings. Every R4 "
                f"{spec.resource_type} search parameter is a typed argument; `params` adds "
                "modifiers, chains and anything else FHIR search accepts. Requires the "
                f"`{permission_name(spec.key)}:read` permission."
            ),
        ),
    }
    if extras.user_link:
        fields[f"search_my_fhir_{spec.key}"] = strawberry.field(
            resolver=_signed(
                search_mine,
                [
                    *filters,
                    keyword("count", CountArg, 50),
                    *paging,
                    keyword("total", TotalArg, None),
                    keyword("include", include_argument(spec, reverse=False), None),
                    keyword("revinclude", include_argument(spec, reverse=True), None),
                ],
                result_type,
            ),
            name=f"searchMyFhir{names.plural}",
            description=(
                f"The same search as `searchFhir{names.plural}` (every argument, the same "
                f"result), restricted to the {names.plural} linked to the calling user (see "
                f"`linkFhir{names.singular}User`) within their own organization. Requires the "
                f"`{permission_name(spec.key)}:read` permission. Only on the `internal` connector."
            ),
        )
        fields[f"get_fhir_{spec.key}_user_link"] = strawberry.field(
            resolver=_signed(user_link, [keyword("id", _ResourceId)], FhirUserLinkType),
            name=f"getFhir{names.singular}UserLink",
            description=(
                f"Which end-user is linked to a {spec.resource_type}: the user id, or null when "
                f"the record is not linked. Requires the `{permission_name(spec.key)}:read` "
                "permission. Only on the `internal` connector."
            ),
        )
    if extras.list_query:
        limit = Annotated[
            int,
            strawberry.argument(
                description="Page size - sent as FHIR `_count` (default 50)."
            ),
        ]
        fields[f"get_fhir_{spec.key}_list"] = strawberry.field(
            resolver=_signed(
                list_matches,
                [*filters, keyword("limit", limit, 50), *paging],
                list[out],
            ),
            name=f"getFhir{names.plural}",
            description=(
                f"Search {names.plural} and return just the matching page - the same filters as "
                f"`searchFhir{names.plural}` (use that one for the total, includes, paging and "
                f"warnings). Requires the `{permission_name(spec.key)}:read` permission."
            ),
        )
    return strawberry.type(
        type(f"Fhir{spec.resource_type}Query", (), fields),
        description=f"Query fields for the {spec.resource_type} resource.",
    )


# ── mutations ───────────────────────────────────────────────────────────────────────────────────


def _mutation_type(spec: ResourceSpec) -> type:
    """The Mutation mixin of one resource."""
    names = names_for(spec)
    model = getattr(fhir_resources, spec.resource_type)
    patch_model = getattr(fhir_resources, f"{spec.resource_type}Patch")
    out = output_type(model)
    extras = EXTRAS.get(spec.key, ResourceExtras())
    create_input = input_type(model)
    patch_input = input_type(patch_model, name=f"Fhir{spec.resource_type}PatchInput")

    async def create(self, info, **kwargs):
        """POST /<Resource> (with `?link_me=true` when `linkMe` is set)."""
        actor = require_gql_permission(info, permission_name(spec.key), "create")
        link_me = bool(kwargs.get("link_me"))
        if link_me:
            _require_internal(spec)
        connector = get_container(info).core.fhir_client()
        translator = translator_for(spec)
        # The input object back to the FHIR document it stands for, checked against the model
        # (a ValidationError becomes a GraphQL error) before it is sent to the backend.
        data = input_to_dict(kwargs["input"])
        model.model_validate(data)
        raw = await connector.post(
            # fhir-server links the new record to the caller's JWT `sub` when asked to.
            translator.list_path() + ("?link_me=true" if link_me else ""),
            translator.to_wire_create(data),
            actor=actor,
            accept=translator.accept,
            inject_audit=False,
        )
        return translator.from_wire(raw)

    async def update(self, info, **kwargs):
        """PATCH /<Resource>/<id> with only the supplied top-level elements."""
        actor = require_gql_permission(info, permission_name(spec.key), "update")
        connector = get_container(info).core.fhir_client()
        translator = translator_for(spec)
        # The merge-patch the caller supplied, as a FHIR fragment, checked against the patch
        # model; the translator turns it into the backend's own PATCH body.
        # Keeps an explicit null so a client can clear an element (see patch_input_to_dict).
        data = patch_input_to_dict(kwargs["input"])
        patch_model.model_validate(data)
        raw = await connector.patch(
            translator.item_path(kwargs["id"]),
            translator.to_wire_patch(data),
            actor=actor,
            accept=translator.accept,
            inject_audit=False,
        )
        return translator.from_wire(raw)

    async def delete(self, info, **kwargs):
        """DELETE /<Resource>/<id>."""
        actor = require_gql_permission(info, permission_name(spec.key), "delete")
        connector = get_container(info).core.fhir_client()
        translator = translator_for(spec)
        await connector.delete(translator.item_path(kwargs["id"]), actor=actor)
        return True

    async def link_user(self, info, **kwargs):
        """PUT /<Resource>/<id>/user: link an IAM user to the record."""
        actor = require_gql_permission(info, permission_name(spec.key), "link")
        _require_internal(spec)
        connector = get_container(info).core.fhir_client()
        raw = await connector.put(
            translator_for(spec).user_link_path(kwargs["id"]),
            {"user_id": kwargs["user_id"]},
            actor=actor,
        )
        return _user_link(spec, raw)

    async def unlink_user(self, info, **kwargs):
        """DELETE /<Resource>/<id>/user: clear the link (the record itself is untouched)."""
        actor = require_gql_permission(info, permission_name(spec.key), "link")
        _require_internal(spec)
        connector = get_container(info).core.fhir_client()
        await connector.delete(
            translator_for(spec).user_link_path(kwargs["id"]), actor=actor
        )
        return True

    create_arg = Annotated[
        create_input,
        strawberry.argument(
            description=f"The {spec.resource_type} to create, in FHIR R4 shape."
        ),
    ]
    patch_arg = Annotated[
        patch_input,
        strawberry.argument(description="Elements to update, in FHIR R4 shape."),
    ]
    fields = {
        f"create_fhir_{spec.key}": strawberry.mutation(
            resolver=_signed(create, [keyword("input", create_arg)], out),
            name=f"createFhir{names.singular}",
            description=(
                f"Create a new {spec.resource_type} from a genuine FHIR R4 payload. "
                f"Requires the `{permission_name(spec.key)}:create` permission."
            ),
        ),
        f"update_fhir_{spec.key}": strawberry.mutation(
            resolver=_signed(
                update,
                [keyword("id", _ResourceId), keyword("input", patch_arg)],
                out,
            ),
            name=f"updateFhir{names.singular}",
            description=(
                f"Partially update a {spec.resource_type}: only the supplied top-level "
                "elements are written, and a supplied list replaces the stored one. Requires "
                f"the `{permission_name(spec.key)}:update` permission."
            ),
        ),
        f"delete_fhir_{spec.key}": strawberry.mutation(
            resolver=_signed(delete, [keyword("id", _ResourceId)], bool),
            name=f"deleteFhir{names.singular}",
            description=(
                f"Permanently delete a {spec.resource_type} by its FHIR resource id. "
                f"Irreversible. Requires the `{permission_name(spec.key)}:delete` permission. Returns true on "
                "success."
            ),
        ),
    }
    if extras.link_on_create:
        # `linkMe` is a second argument of the create mutation, after the resource itself.
        link_me_arg = Annotated[
            bool,
            strawberry.argument(
                description=(
                    "Link the new record to the calling user (self-signup): the user's own "
                    f"`searchMyFhir...` then returns it. Needs only `{permission_name(spec.key)}"
                    ":create`. Fails if that user is already linked to another record in the "
                    "organization. Only on the `internal` connector."
                )
            ),
        ]
        fields[f"create_fhir_{spec.key}"] = strawberry.mutation(
            resolver=_signed(
                create,
                [keyword("input", create_arg), keyword("link_me", link_me_arg, False)],
                out,
            ),
            name=f"createFhir{names.singular}",
            description=(
                f"Create a new {spec.resource_type} from a genuine FHIR R4 payload. "
                f"Requires the `{permission_name(spec.key)}:create` permission."
            ),
        )
    if extras.user_link:
        user_id_arg = Annotated[
            str,
            strawberry.argument(
                description="The IAM user id (the user's JWT `sub`) to link to the record."
            ),
        ]
        fields[f"link_fhir_{spec.key}_user"] = strawberry.mutation(
            resolver=_signed(
                link_user,
                [keyword("id", _ResourceId), keyword("user_id", user_id_arg)],
                FhirUserLinkType,
            ),
            name=f"linkFhir{names.singular}User",
            description=(
                f"Link an IAM user to a {spec.resource_type}, so that user's "
                f"`searchMyFhir{names.plural}` returns it. Replaces any previous link; linking the "
                "same user again changes nothing. A user can be linked to at most one record per "
                f"organization. Requires the separate `{permission_name(spec.key)}:link` "
                "permission (it is how a verification flow or an admin confirms who a person is). "
                "Only on the `internal` connector."
            ),
        )
        fields[f"unlink_fhir_{spec.key}_user"] = strawberry.mutation(
            resolver=_signed(unlink_user, [keyword("id", _ResourceId)], bool),
            name=f"unlinkFhir{names.singular}User",
            description=(
                f"Clear the user link of a {spec.resource_type}. Safe to repeat. The record "
                f"itself is untouched. Requires the `{permission_name(spec.key)}:link` "
                "permission. Returns true. Only on the `internal` connector."
            ),
        )
    # An append-only resource has no PATCH or DELETE on the backend, so offering the mutations
    # would only produce 405s: leave them out of the schema.
    if EXTRAS.get(spec.key, ResourceExtras()).append_only:
        fields.pop(f"update_fhir_{spec.key}")
        fields.pop(f"delete_fhir_{spec.key}")
    return strawberry.type(
        type(f"Fhir{spec.resource_type}Mutation", (), fields),
        description=f"Mutation fields for the {spec.resource_type} resource.",
    )


def build_resource(spec: ResourceSpec) -> tuple[type, type]:
    """The (Query mixin, Mutation mixin) of one resource, ready to compose into the schema."""
    return _query_type(spec), _mutation_type(spec)
