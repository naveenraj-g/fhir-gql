"""
Live end-to-end check of every resource through a running gateway, on whichever connector it is
configured for.

For each resource it:

1. creates a record with a valid R4 payload (`PAYLOADS`) and compares every element sent with what
   comes back;
2. reads it by id and finds it with a search on `id`;
3. runs one search per typed search parameter, plus one with every supported `include`;
4. updates one element and checks the rest survived;
5. deletes it and checks it is gone.

Records are created in dependency order (a Slot needs a Schedule) and deleted in reverse, so the
backend is left as it was found. It writes to the backend: point it at a test instance only.

    uv run python scripts/live_check.py <token-file> [--url http://127.0.0.1:8005/gql/fhir]
        [--only patient,observation] [--report report.json]

The token needs `<resource>:create|read|update|delete` for every resource checked, and the
gateway's write rate limit must be raised (RATE_LIMIT__WRITE_LIMIT, RATE_LIMIT__READ_LIMIT).
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

# Make `app` importable when the script is run from the repo root.
sys.path.insert(0, str(Path(__file__).parents[1]))

from app.gql.fhir.resource import names_for
from app.gql.fhir.resource.extras import EXTRAS
from app.gql.fhir.resource.search_args import graphql_name
from app.gql.fhir.schema import schema
from app.schemas.fhir.resource_catalog import CATALOG

_BASE = "https://fhir-server.dev/fhir"
# The one element the update step writes: every resource has it.
_RULES = f"{_BASE}/rules/live-check"


def text(value: str) -> dict:
    """A text-only CodeableConcept: valid for non-required bindings, no terminology lookup."""
    return {"text": value}


def ref(key: str) -> dict:
    """A reference to the record this run created for `key` (filled in at send time)."""
    return {"reference": f"@{key}"}


# resource key -> a valid R4 payload. Order is creation order: a payload may only refer to
# resources listed above it.
PAYLOADS: dict[str, dict] = {
    "organization": {"active": True, "name": "Live Check Organization"},
    "endpoint": {
        "status": "active",
        "connectionType": {
            "system": "http://terminology.hl7.org/CodeSystem/endpoint-connection-type",
            "code": "hl7-fhir-rest",
        },
        "payloadType": [text("any")],
        "address": f"{_BASE}/endpoint",
    },
    "location": {
        "status": "active",
        "name": "Live Check Room",
        "managingOrganization": ref("organization"),
    },
    "practitioner": {"active": True, "name": [{"family": "Check", "given": ["Live"]}]},
    "practitioner_role": {
        "active": True,
        "practitioner": ref("practitioner"),
        "organization": ref("organization"),
    },
    "healthcare_service": {
        "name": "Live Check Service",
        "providedBy": ref("organization"),
    },
    "patient": {
        "active": True,
        "name": [{"family": "Check", "given": ["Pat"]}],
        "gender": "female",
        "birthDate": "1990-05-01",
    },
    "related_person": {"patient": ref("patient"), "active": True},
    "group": {"type": "person", "actual": True, "name": "Live Check Group"},
    "care_team": {"status": "active", "subject": ref("patient")},
    "schedule": {"active": True, "actor": [ref("practitioner")]},
    "slot": {
        "schedule": ref("schedule"),
        "status": "free",
        "start": "2027-01-01T09:00:00+00:00",
        "end": "2027-01-01T09:30:00+00:00",
    },
    "appointment": {
        "status": "proposed",
        "participant": [{"actor": ref("patient"), "status": "needs-action"}],
    },
    "appointment_response": {
        "appointment": ref("appointment"),
        "actor": ref("patient"),
        "participantStatus": "accepted",
    },
    "episode_of_care": {"status": "active", "patient": ref("patient")},
    "encounter": {
        "status": "planned",
        "class": {
            "system": "http://terminology.hl7.org/CodeSystem/v3-ActCode",
            "code": "AMB",
        },
        "subject": ref("patient"),
    },
    "condition": {
        "clinicalStatus": {
            "coding": [
                {
                    "system": "http://terminology.hl7.org/CodeSystem/condition-clinical",
                    "code": "active",
                }
            ]
        },
        "code": text("Cough"),
        "subject": ref("patient"),
    },
    "allergy_intolerance": {
        "clinicalStatus": {
            "coding": [
                {
                    "system": "http://terminology.hl7.org/CodeSystem/allergyintolerance-clinical",
                    "code": "active",
                }
            ]
        },
        "code": text("Peanut"),
        "patient": ref("patient"),
    },
    "procedure": {
        "status": "completed",
        "code": text("Check-up"),
        "subject": ref("patient"),
    },
    "specimen": {"type": text("Blood"), "subject": ref("patient")},
    "observation": {
        "status": "final",
        "code": text("Body weight"),
        "subject": ref("patient"),
        "valueQuantity": {"value": 70.5, "unit": "kg"},
    },
    "diagnostic_report": {
        "status": "final",
        "code": text("Panel"),
        "subject": ref("patient"),
    },
    "medication": {"code": text("Paracetamol")},
    "medication_knowledge": {"code": text("Paracetamol")},
    "medication_request": {
        "status": "active",
        "intent": "order",
        "medicationCodeableConcept": text("Paracetamol"),
        "subject": ref("patient"),
    },
    "medication_dispense": {
        "status": "completed",
        "medicationCodeableConcept": text("Paracetamol"),
        "subject": ref("patient"),
    },
    "medication_administration": {
        "status": "completed",
        "medicationCodeableConcept": text("Paracetamol"),
        "subject": ref("patient"),
        "effectiveDateTime": "2026-01-01T09:00:00+00:00",
    },
    "medication_statement": {
        "status": "active",
        "medicationCodeableConcept": text("Paracetamol"),
        "subject": ref("patient"),
    },
    "immunization": {
        "status": "completed",
        "vaccineCode": text("Influenza"),
        "patient": ref("patient"),
        "occurrenceDateTime": "2026-01-01",
    },
    "immunization_evaluation": {
        "status": "completed",
        "patient": ref("patient"),
        "targetDisease": text("Influenza"),
        "immunizationEvent": ref("immunization"),
        "doseStatus": text("Valid"),
    },
    "immunization_recommendation": {
        "patient": ref("patient"),
        "date": "2026-01-01",
        "recommendation": [
            {"vaccineCode": [text("Influenza")], "forecastStatus": text("Due")}
        ],
    },
    "family_member_history": {
        "status": "completed",
        "patient": ref("patient"),
        "relationship": text("Mother"),
    },
    "risk_assessment": {"status": "final", "subject": ref("patient")},
    "clinical_impression": {"status": "completed", "subject": ref("patient")},
    "detected_issue": {"status": "final", "patient": ref("patient")},
    "goal": {
        "lifecycleStatus": "active",
        "description": text("Walk daily"),
        "subject": ref("patient"),
    },
    "service_request": {
        "status": "active",
        "intent": "order",
        "code": text("X-ray"),
        "subject": ref("patient"),
    },
    "care_plan": {"status": "active", "intent": "plan", "subject": ref("patient")},
    "task": {"status": "requested", "intent": "order", "for": ref("patient")},
    "flag": {"status": "active", "code": text("Falls risk"), "subject": ref("patient")},
    "consent": {
        "status": "active",
        "scope": text("Patient privacy"),
        "category": [text("Privacy")],
        "patient": ref("patient"),
        "policyRule": text("Opt in"),
    },
    "communication": {"status": "completed", "subject": ref("patient")},
    "communication_request": {"status": "active", "subject": ref("patient")},
    "questionnaire": {"status": "draft", "title": "Live Check Questionnaire"},
    "questionnaire_response": {"status": "in-progress", "subject": ref("patient")},
    "document_reference": {
        "status": "current",
        "subject": ref("patient"),
        "content": [{"attachment": {"url": f"{_BASE}/document"}}],
    },
    "activity_definition": {"status": "draft", "title": "Live Check Activity"},
    "plan_definition": {"status": "draft", "title": "Live Check Plan"},
    "observation_definition": {"code": text("Body weight")},
    "specimen_definition": {"typeCollected": text("Blood")},
    "measure": {"status": "draft", "title": "Live Check Measure"},
    "measure_report": {
        "status": "complete",
        "type": "summary",
        "measure": f"{_BASE}/Measure/live-check",
        "period": {"start": "2026-01-01", "end": "2026-12-31"},
    },

    # -- second batch: every other resource fhir-server serves. Order matters: a payload may
    # only refer to resources created above it.
    "basic": {"code": text("Live check record"), "subject": ref("patient")},
    "body_structure": {"patient": ref("patient"), "description": "Live check"},
    "device": {"status": "active", "patient": ref("patient")},
    "device_metric": {
        "type": text("Heart rate"),
        "category": "measurement",
        "source": ref("device"),
    },
    "device_request": {
        "intent": "order",
        "subject": ref("patient"),
        "codeCodeableConcept": text("Wheelchair"),
    },
    "device_use_statement": {
        "status": "active",
        "subject": ref("patient"),
        "device": ref("device"),
    },
    "substance": {"code": text("Live check substance")},
    "person": {"name": [{"family": "Check", "given": ["Per"]}], "gender": "male"},
    "organization_affiliation": {
        "active": True,
        "organization": ref("organization"),
        "participatingOrganization": ref("organization"),
    },
    "linkage": {"item": [{"type": "source", "resource": ref("patient")}]},
    "list_resource": {
        "status": "current",
        "mode": "working",
        "subject": ref("patient"),
    },
    "composition": {
        "status": "final",
        "type": text("Discharge summary"),
        "date": "2026-01-01T00:00:00+00:00",
        "author": [ref("practitioner")],
        "title": "Live Check Composition",
        "subject": ref("patient"),
    },
    "document_manifest": {"status": "current", "content": [ref("patient")]},
    "media": {
        "status": "completed",
        "subject": ref("patient"),
        "content": {"url": f"{_BASE}/media"},
    },
    "imaging_study": {"status": "available", "subject": ref("patient")},
    "nutrition_order": {
        "status": "active",
        "intent": "order",
        "patient": ref("patient"),
        "dateTime": "2026-01-01T00:00:00+00:00",
    },
    "request_group": {
        "status": "active",
        "intent": "order",
        "subject": ref("patient"),
    },
    "supply_request": {
        "itemCodeableConcept": text("Gloves"),
        "quantity": {"value": 1},
    },
    "supply_delivery": {"status": "completed", "patient": ref("patient")},
    "vision_prescription": {
        "status": "active",
        "created": "2026-01-01T00:00:00+00:00",
        "patient": ref("patient"),
        "dateWritten": "2026-01-01T00:00:00+00:00",
        "prescriber": ref("practitioner"),
        "lensSpecification": [{"eye": "right", "product": text("Single vision")}],
    },
    "adverse_event": {"actuality": "actual", "subject": ref("patient")},
    "provenance": {
        "target": [ref("patient")],
        "recorded": "2026-01-01T00:00:00+00:00",
        "agent": [{"who": ref("practitioner")}],
    },
    "audit_event": {
        "type": {
            "system": "http://dicom.nema.org/resources/ontology/DCM",
            "code": "110100",
        },
        "recorded": "2026-01-01T00:00:00+00:00",
        "agent": [{"requestor": True, "who": ref("practitioner")}],
        "source": {"observer": ref("organization")},
    },
    "message_header": {
        "eventUri": f"{_BASE}/event/live-check",
        "source": {"endpoint": f"{_BASE}/source"},
    },
    "subscription": {
        "status": "requested",
        "reason": "Live check",
        "criteria": "Observation?status=final",
        "channel": {"type": "rest-hook", "endpoint": f"{_BASE}/hook"},
    },
    "library": {
        "status": "draft",
        "type": {
            "coding": [
                {
                    "system": "http://terminology.hl7.org/CodeSystem/library-type",
                    "code": "logic-library",
                }
            ]
        },
        "title": "Live Check Library",
    },
    "contract": {"status": "draft", "subject": [ref("patient")]},
    "research_study": {"status": "active", "title": "Live Check Study"},
    "research_subject": {
        "status": "candidate",
        "study": ref("research_study"),
        "individual": ref("patient"),
    },
    "coverage": {
        "status": "active",
        "beneficiary": ref("patient"),
        "payor": [ref("organization")],
    },
    "coverage_eligibility_request": {
        "status": "active",
        "purpose": ["benefits"],
        "patient": ref("patient"),
        "created": "2026-01-01T00:00:00+00:00",
        "insurer": ref("organization"),
    },
    "coverage_eligibility_response": {
        "status": "active",
        "purpose": ["benefits"],
        "patient": ref("patient"),
        "created": "2026-01-01T00:00:00+00:00",
        "request": ref("coverage_eligibility_request"),
        "outcome": "complete",
        "insurer": ref("organization"),
    },
    "claim": {
        "status": "active",
        "type": {
            "coding": [
                {
                    "system": "http://terminology.hl7.org/CodeSystem/claim-type",
                    "code": "professional",
                }
            ]
        },
        "use": "claim",
        "patient": ref("patient"),
        "created": "2026-01-01T00:00:00+00:00",
        "provider": ref("practitioner"),
        "priority": {
            "coding": [
                {
                    "system": "http://terminology.hl7.org/CodeSystem/processpriority",
                    "code": "normal",
                }
            ]
        },
        "insurance": [{"sequence": 1, "focal": True, "coverage": ref("coverage")}],
    },
    "claim_response": {
        "status": "active",
        "type": {
            "coding": [
                {
                    "system": "http://terminology.hl7.org/CodeSystem/claim-type",
                    "code": "professional",
                }
            ]
        },
        "use": "claim",
        "patient": ref("patient"),
        "created": "2026-01-01T00:00:00+00:00",
        "insurer": ref("organization"),
        "outcome": "complete",
        "request": ref("claim"),
    },
    "account": {"status": "active", "name": "Live Check Account"},
    "charge_item": {
        "status": "planned",
        "code": text("Consultation"),
        "subject": ref("patient"),
    },
    "charge_item_definition": {
        "url": f"{_BASE}/ChargeItemDefinition/live-check",
        "status": "draft",
        "title": "Live Check Charge",
    },
    "invoice": {"status": "draft", "subject": ref("patient")},
    "explanation_of_benefit": {
        "status": "active",
        "type": {
            "coding": [
                {
                    "system": "http://terminology.hl7.org/CodeSystem/claim-type",
                    "code": "professional",
                }
            ]
        },
        "use": "claim",
        "patient": ref("patient"),
        "created": "2026-01-01T00:00:00+00:00",
        "insurer": ref("organization"),
        "provider": ref("practitioner"),
        "outcome": "complete",
        "insurance": [{"focal": True, "coverage": ref("coverage")}],
    },
    "insurance_plan": {"status": "active", "name": "Live Check Plan"},
    "payment_reconciliation": {
        "status": "active",
        "created": "2026-01-01T00:00:00+00:00",
        "paymentDate": "2026-01-02",
        "paymentAmount": {"value": 1, "currency": "USD"},
    },
    "payment_notice": {
        "status": "active",
        "created": "2026-01-01T00:00:00+00:00",
        "payment": ref("payment_reconciliation"),
        "recipient": ref("organization"),
        "amount": {"value": 1, "currency": "USD"},
    },
}

# A value of the right FHIR syntax for a parameter whose catalog entry has no example.
_SAMPLES = {
    "string": "a",
    "token": "a",
    "date": "2024",
    "number": "1",
    "quantity": "1",
    "uri": "http://fhir-server.dev/x",
    "composite": "a$b",
    "special": "1|1",
}


class Gateway:
    """The running gateway: one authenticated GraphQL POST at a time."""

    def __init__(self, url: str, token: str) -> None:
        self.url, self.token = url, token

    def __call__(self, query: str, variables: dict | None = None) -> dict:
        request = urllib.request.Request(
            self.url,
            data=json.dumps({"query": query, "variables": variables or {}}).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.token}",
            },
        )
        for attempt in range(6):
            try:
                with urllib.request.urlopen(request, timeout=90) as response:
                    reply = json.loads(response.read())
            except urllib.error.HTTPError as error:
                reply = {
                    "errors": [
                        {"message": f"HTTP {error.code}: {error.read()[:300]!r}"}
                    ]
                }
            except OSError as error:
                reply = {"errors": [{"message": f"request failed: {error}"}]}
            # A backend or gateway rate limit: wait and try again.
            if "429" not in json.dumps(reply.get("errors", "")) or attempt == 5:
                return reply
            time.sleep(10)
        return reply


def selection(graphql_type, value) -> str:
    """The selection set that reads back exactly the elements present in `value`."""
    # Unwrap non-null and list wrappers to the named type.
    while hasattr(graphql_type, "of_type"):
        graphql_type = graphql_type.of_type
    fields = getattr(graphql_type, "fields", None)
    if not fields:
        return ""  # a scalar (including JSON): nothing to select
    items = value if isinstance(value, list) else [value]
    merged: dict = {}
    for item in items:
        merged.update(item)
    return (
        "{ "
        + " ".join(f"{k} {selection(fields[k].type, v)}" for k, v in merged.items())
        + " }"
    )


def missing(sent, got, path: str = "") -> list[str]:
    """Every element of `sent` that `got` does not carry unchanged."""
    if isinstance(sent, dict):
        if not isinstance(got, dict):
            return [f"{path}: {got!r}"]
        return [
            m for k, v in sent.items() for m in missing(v, got.get(k), f"{path}.{k}")
        ]
    if isinstance(sent, list):
        if not isinstance(got, list) or len(got) != len(sent):
            return [f"{path}: {got!r}"]
        return [
            m for i, v in enumerate(sent) for m in missing(v, got[i], f"{path}[{i}]")
        ]
    return [] if sent == got else [f"{path}: sent {sent!r}, got {got!r}"]


def resolve(value, ids: dict[str, str]):
    """Replace each `@key` reference with `Type/id` of the record created for `key`."""
    if isinstance(value, dict):
        return {k: resolve(v, ids) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve(v, ids) for v in value]
    if isinstance(value, str) and value.startswith("@"):
        key = value[1:]
        return f"{CATALOG[key].resource_type}/{ids.get(key, '0')}"
    return value


def message(reply: dict) -> str:
    """The first error of a reply, shortened."""
    errors = reply.get("errors") or [{"message": "no data"}]
    return errors[0]["message"][:300]


def check_searches(gateway: Gateway, key: str, record_id: str, report: dict) -> None:
    """One search per typed parameter, then one with every supported include."""
    spec = CATALOG[key]
    names = names_for(spec)
    field = f"searchFhir{names.plural}"
    arguments = schema._schema.query_type.fields[field].args
    for param in spec.params:
        name = graphql_name(param.name)
        if str(arguments[name].type) == "Boolean":
            literal = "true"
        else:
            sample = param.example or _SAMPLES.get(param.type)
            if sample is None:  # a reference parameter without an example
                target = param.targets[0] if param.targets else "Patient"
                sample = f"{target}/1"
            literal = json.dumps(sample)
        reply = gateway(f"{{ {field}({name}: {literal}, count: 1) {{ warnings }} }}")
        if reply.get("errors"):
            report["search_errors"][param.name] = message(reply)
        elif reply["data"][field]["warnings"]:
            report["search_errors"][param.name] = reply["data"][field]["warnings"][0]
    for direction, values in (
        ("include", spec.includes),
        ("revinclude", spec.revincludes),
    ):
        for value in values:
            reply = gateway(
                f'{{ {field}(id: "{record_id}", {direction}: [{json.dumps(value)}]) '
                "{ warnings } }"
            )
            if reply.get("errors"):
                report["include_errors"][f"{direction} {value}"] = message(reply)
            elif reply["data"][field]["warnings"]:
                report["include_errors"][f"{direction} {value}"] = reply["data"][field][
                    "warnings"
                ][0]


def create(gateway: Gateway, key: str, ids: dict, report: dict) -> None:
    """Create the resource's payload and compare what comes back."""
    spec = CATALOG[key]
    names = names_for(spec)
    field = f"createFhir{names.singular}"
    payload = resolve(PAYLOADS[key], ids)
    returned = schema._schema.mutation_type.fields[field].type
    select = selection(returned, {"id": "", **payload})
    reply = gateway(
        f"mutation($i: Fhir{spec.resource_type}Input!) {{ {field}(input: $i) {select} }}",
        {"i": payload},
    )
    record = (reply.get("data") or {}).get(field)
    if not record:
        report["failures"].append(f"create: {message(reply)}")
        return
    ids[key] = record["id"]
    for problem in missing(payload, record):
        report["failures"].append(f"create round-trip {problem}")


def check_reads_and_update(gateway: Gateway, key: str, ids: dict, report: dict) -> None:
    """Read, search by id, typed searches, update."""
    spec = CATALOG[key]
    names = names_for(spec)
    record_id = ids[key]
    payload = resolve(PAYLOADS[key], ids)
    get = f"getFhir{names.singular}"
    returned = schema._schema.query_type.fields[get].type
    select = selection(returned, {"id": "", **payload})

    reply = gateway(f'{{ {get}(id: "{record_id}") {select} }}')
    record = (reply.get("data") or {}).get(get)
    if not record:
        report["failures"].append(f"get: {message(reply)}")
    elif missing(payload, record):
        report["failures"].append(f"get differs: {missing(payload, record)[:3]}")

    search = f"searchFhir{names.plural}"
    reply = gateway(
        f'{{ {search}(id: "{record_id}", total: ACCURATE) '
        f"{{ total {names.plural_attr} {{ id }} }} }}"
    )
    found = (reply.get("data") or {}).get(search)
    if not found:
        report["failures"].append(f"search by id: {message(reply)}")
    elif [r["id"] for r in found[names.plural_attr]] != [record_id]:
        report["failures"].append(f"search by id returned {found}")

    check_searches(gateway, key, record_id, report)

    # An append-only resource (AuditEvent) has no update mutation to check.
    if spec.key in EXTRAS and EXTRAS[spec.key].append_only:
        return

    update = f"updateFhir{names.singular}"
    select = selection(returned, {"id": "", "implicitRules": "", **payload})
    reply = gateway(
        f"mutation($i: Fhir{spec.resource_type}PatchInput!) "
        f'{{ {update}(id: "{record_id}", input: $i) {select} }}',
        {"i": {"implicitRules": _RULES}},
    )
    record = (reply.get("data") or {}).get(update)
    if not record:
        report["failures"].append(f"update: {message(reply)}")
    else:
        for problem in missing({**payload, "implicitRules": _RULES}, record):
            report["failures"].append(f"after update {problem}")


def delete(gateway: Gateway, key: str, ids: dict, report: dict) -> None:
    """Delete the record and check it no longer reads."""
    names = names_for(CATALOG[key])
    # An append-only resource cannot be deleted: the record stays on the test backend.
    if key in EXTRAS and EXTRAS[key].append_only:
        return
    field = f"deleteFhir{names.singular}"
    reply = gateway(f'mutation {{ {field}(id: "{ids[key]}") }}')
    if (reply.get("data") or {}).get(field) is not True:
        report["failures"].append(f"delete: {message(reply)}")
        return
    get = f"getFhir{names.singular}"
    reply = gateway(f'{{ {get}(id: "{ids[key]}") {{ id }} }}')
    if not reply.get("errors"):
        report["failures"].append("still readable after delete")


def main() -> int:
    """Run the check and print one line per resource; exit 1 on any CRUD failure."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("token_file")
    parser.add_argument("--url", default="http://127.0.0.1:8005/gql/fhir")
    parser.add_argument(
        "--only", help="comma-separated resource keys (dependencies included)"
    )
    parser.add_argument("--report", help="write the full result as JSON")
    options = parser.parse_args()

    uncovered = set(CATALOG) - set(PAYLOADS)
    if uncovered:
        raise SystemExit(f"add a payload for: {sorted(uncovered)}")
    gateway = Gateway(options.url, Path(options.token_file).read_text().strip())

    wanted = set(options.only.split(",")) if options.only else set(PAYLOADS)
    # Pull in everything the wanted resources refer to.
    for key in reversed(list(PAYLOADS)):
        if key in wanted:
            wanted |= {
                part.split('"')[0] for part in json.dumps(PAYLOADS[key]).split('"@')[1:]
            }
    keys = [k for k in PAYLOADS if k in wanted]

    ids: dict[str, str] = {}
    reports = {
        k: {"failures": [], "search_errors": {}, "include_errors": {}} for k in keys
    }
    try:
        for key in keys:
            create(gateway, key, ids, reports[key])
        for key in keys:
            if key in ids:
                check_reads_and_update(gateway, key, ids, reports[key])
    finally:
        # Newest first, so nothing is deleted while another record still points at it.
        for key in reversed(keys):
            if key in ids:
                delete(gateway, key, ids, reports[key])

    failed = 0
    for key, report in reports.items():
        failed += bool(report["failures"])
        print(
            f"{'FAIL' if report['failures'] else 'PASS'} {key}"
            f"  params rejected {len(report['search_errors'])}/{len(CATALOG[key].params)}"
            f"  includes rejected {len(report['include_errors'])}"
        )
        for failure in report["failures"][:6]:
            print(f"     {failure}")
    print(
        f"\n{len(keys) - failed}/{len(keys)} resources passed create/read/search/update/delete"
    )
    if options.report:
        Path(options.report).write_text(json.dumps(reports, indent=1), encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
