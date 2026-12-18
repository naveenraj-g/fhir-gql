"""
The typed search arguments of one resource, declared from its catalog entry.

Every FHIR R4 search parameter of a resource becomes a GraphQL argument, named per the FHIR
GraphQL convention (`address-city` -> `addressCity`), with the parameter's description, value
syntax and an example - which is what GraphQL clients and AI tools read. Values use FHIR search
syntax unchanged. The common and result parameters (`id`, `params`, `count`, ...) mean the same
on every resource and are declared once in app.gql.fhir.search.
"""

import inspect
import typing
from dataclasses import dataclass
from typing import Annotated, Any

import strawberry

from app.gql.fhir.search import REFERENCE_DOC, STRING_DOC, TOKEN_DOC
from app.schemas.fhir.resource_spec import ResourceSpec, SearchParamSpec

# FHIR names whose GraphQL name is not the mechanical camelCase of the parameter. Kept so that
# callers of the first two resources are not broken.
_NAME_OVERRIDES = {"address-postalcode": "addressPostalCode"}

# The value-syntax help appended to a parameter's description, per FHIR parameter type.
_TYPE_DOCS = {
    "string": STRING_DOC,
    "token": TOKEN_DOC,
    "reference": REFERENCE_DOC,
    "date": (
        " FHIR date: `[prefix]YYYY[-MM[-DD[Thh:mm:ss[Z|+hh:mm]]]]`, prefixes eq, ne, gt, lt, "
        "ge, le, sa, eb, ap. Comma = OR; repeat through `params` for a range."
    ),
    "number": " FHIR number: `[prefix]number`. Comma = OR.",
    "quantity": " FHIR quantity: `[prefix]number[|system|code]`. Comma = OR.",
    "uri": " FHIR uri: an exact, case-sensitive match. Comma = OR.",
    "composite": " FHIR composite: the parts separated by `$`. Comma = OR.",
}


@dataclass(frozen=True)
class SearchArgument:
    """One typed search argument and how to turn its value back into a FHIR parameter."""

    # The FHIR search parameter name sent to the backend.
    fhir_name: str
    # The GraphQL argument name.
    gql_name: str
    # The resolver's keyword name. Prefixed so a FHIR name that is a Python keyword
    # (`class`, `for`) or shadows a built-in is still a legal identifier.
    python_name: str
    # The inspect.Parameter Strawberry reads the argument from.
    parameter: inspect.Parameter


def graphql_name(fhir_name: str) -> str:
    """`general-practitioner` -> `generalPractitioner` (with the compatibility overrides)."""
    if fhir_name in _NAME_OVERRIDES:
        return _NAME_OVERRIDES[fhir_name]
    head, *rest = fhir_name.replace("_", "-").split("-")
    return head + "".join(part[:1].upper() + part[1:] for part in rest)


def keyword(name: str, annotation: Any, default: Any = inspect.Parameter.empty):
    """One keyword argument of a generated resolver signature."""
    return inspect.Parameter(
        name,
        inspect.Parameter.KEYWORD_ONLY,
        annotation=annotation,
        default=default,
    )


def _description(spec: ResourceSpec, param: SearchParamSpec) -> str:
    """What a caller needs to use this parameter: meaning, syntax, targets, example."""
    # `near` and composite parameters carry their full syntax in the server's own description.
    text = f"{spec.resource_type} `{param.name}`: {param.description.rstrip('.')}."
    text += _TYPE_DOCS.get(param.type, "")
    if param.any_target:
        text += " May point at any resource type: use `Type/id`."
    elif param.targets:
        text += f" Targets: {', '.join(param.targets)}."
    if param.example:
        text += f" Example: `{param.example}`."
    return text


def _is_boolean(model: type, param: SearchParamSpec) -> bool:
    """True for `active`, the one parameter exposed as a GraphQL Boolean (where it is one)."""
    field = model.model_fields.get("active")
    if param.name != "active" or field is None:
        return False
    # The generated annotation is `Annotated[bool, ...] | None`: look through both wrappers.
    pending = [field.annotation]
    while pending:
        annotation = pending.pop()
        if annotation is bool:
            return True
        if typing.get_origin(annotation) is Annotated:
            pending.append(typing.get_args(annotation)[0])
        else:
            pending.extend(typing.get_args(annotation))
    return False


def search_arguments(spec: ResourceSpec, model: type) -> list[SearchArgument]:
    """The typed arguments of `spec`'s search query, in the catalog's order."""
    arguments = []
    for param in spec.params:
        name = graphql_name(param.name)
        value_type = bool if _is_boolean(model, param) else str
        annotation = Annotated[
            value_type | None,
            strawberry.argument(name=name, description=_description(spec, param)),
        ]
        python_name = f"p_{name}"
        arguments.append(
            SearchArgument(
                fhir_name=param.name,
                gql_name=name,
                python_name=python_name,
                parameter=keyword(python_name, annotation, None),
            )
        )
    return arguments


def include_argument(spec: ResourceSpec, *, reverse: bool) -> Any:
    """The `include` / `revinclude` argument, listing the values the server supports."""
    values = spec.revincludes if reverse else spec.includes
    kind = "_revinclude" if reverse else "_include"
    what = (
        "resources that point at the matches"
        if reverse
        else "resources the matches point to"
    )
    supported = ", ".join(f"`{v}`" for v in values) if values else "none"
    return Annotated[
        list[str] | None,
        strawberry.argument(
            description=(
                f"FHIR `{kind}`: also return {what}. Supported on fhir-server: {supported}. "
                f"For `:iterate`, send `{kind}:iterate` through `params`."
            )
        ),
    ]


def filter_values(
    arguments: list[SearchArgument], kwargs: dict[str, Any]
) -> dict[str, str | None]:
    """The resolver's typed arguments -> {FHIR parameter name: value as FHIR text}."""
    filters: dict[str, str | None] = {}
    for argument in arguments:
        value = kwargs.get(argument.python_name)
        # FHIR writes booleans as lower-case token text.
        if isinstance(value, bool):
            value = "true" if value else "false"
        filters[argument.fhir_name] = value
    return filters
