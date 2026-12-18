"""Fully-typed FHIR R4 resource models (generated; see scripts/generate_fhir_resources.py)."""

from app.schemas.fhir.resources.account import Account, AccountPatch
from app.schemas.fhir.resources.activity_definition import (
    ActivityDefinition,
    ActivityDefinitionPatch,
)
from app.schemas.fhir.resources.adverse_event import AdverseEvent, AdverseEventPatch
from app.schemas.fhir.resources.allergy_intolerance import (
    AllergyIntolerance,
    AllergyIntolerancePatch,
)
from app.schemas.fhir.resources.appointment import Appointment, AppointmentPatch
from app.schemas.fhir.resources.appointment_response import (
    AppointmentResponse,
    AppointmentResponsePatch,
)
from app.schemas.fhir.resources.audit_event import AuditEvent, AuditEventPatch
from app.schemas.fhir.resources.basic import Basic, BasicPatch
from app.schemas.fhir.resources.body_structure import BodyStructure, BodyStructurePatch
from app.schemas.fhir.resources.care_plan import CarePlan, CarePlanPatch
from app.schemas.fhir.resources.care_team import CareTeam, CareTeamPatch
from app.schemas.fhir.resources.charge_item import ChargeItem, ChargeItemPatch
from app.schemas.fhir.resources.charge_item_definition import (
    ChargeItemDefinition,
    ChargeItemDefinitionPatch,
)
from app.schemas.fhir.resources.claim import Claim, ClaimPatch
from app.schemas.fhir.resources.claim_response import ClaimResponse, ClaimResponsePatch
from app.schemas.fhir.resources.clinical_impression import (
    ClinicalImpression,
    ClinicalImpressionPatch,
)
from app.schemas.fhir.resources.communication import Communication, CommunicationPatch
from app.schemas.fhir.resources.communication_request import (
    CommunicationRequest,
    CommunicationRequestPatch,
)
from app.schemas.fhir.resources.composition import Composition, CompositionPatch
from app.schemas.fhir.resources.condition import Condition, ConditionPatch
from app.schemas.fhir.resources.consent import Consent, ConsentPatch
from app.schemas.fhir.resources.contract import Contract, ContractPatch
from app.schemas.fhir.resources.coverage import Coverage, CoveragePatch
from app.schemas.fhir.resources.coverage_eligibility_request import (
    CoverageEligibilityRequest,
    CoverageEligibilityRequestPatch,
)
from app.schemas.fhir.resources.coverage_eligibility_response import (
    CoverageEligibilityResponse,
    CoverageEligibilityResponsePatch,
)
from app.schemas.fhir.resources.detected_issue import DetectedIssue, DetectedIssuePatch
from app.schemas.fhir.resources.device import Device, DevicePatch
from app.schemas.fhir.resources.device_metric import DeviceMetric, DeviceMetricPatch
from app.schemas.fhir.resources.device_request import DeviceRequest, DeviceRequestPatch
from app.schemas.fhir.resources.device_use_statement import (
    DeviceUseStatement,
    DeviceUseStatementPatch,
)
from app.schemas.fhir.resources.diagnostic_report import (
    DiagnosticReport,
    DiagnosticReportPatch,
)
from app.schemas.fhir.resources.document_manifest import (
    DocumentManifest,
    DocumentManifestPatch,
)
from app.schemas.fhir.resources.document_reference import (
    DocumentReference,
    DocumentReferencePatch,
)
from app.schemas.fhir.resources.encounter import Encounter, EncounterPatch
from app.schemas.fhir.resources.endpoint import Endpoint, EndpointPatch
from app.schemas.fhir.resources.episode_of_care import EpisodeOfCare, EpisodeOfCarePatch
from app.schemas.fhir.resources.explanation_of_benefit import (
    ExplanationOfBenefit,
    ExplanationOfBenefitPatch,
)
from app.schemas.fhir.resources.family_member_history import (
    FamilyMemberHistory,
    FamilyMemberHistoryPatch,
)
from app.schemas.fhir.resources.flag import Flag, FlagPatch
from app.schemas.fhir.resources.goal import Goal, GoalPatch
from app.schemas.fhir.resources.group import Group, GroupPatch
from app.schemas.fhir.resources.healthcare_service import (
    HealthcareService,
    HealthcareServicePatch,
)
from app.schemas.fhir.resources.imaging_study import ImagingStudy, ImagingStudyPatch
from app.schemas.fhir.resources.immunization import Immunization, ImmunizationPatch
from app.schemas.fhir.resources.immunization_evaluation import (
    ImmunizationEvaluation,
    ImmunizationEvaluationPatch,
)
from app.schemas.fhir.resources.immunization_recommendation import (
    ImmunizationRecommendation,
    ImmunizationRecommendationPatch,
)
from app.schemas.fhir.resources.insurance_plan import InsurancePlan, InsurancePlanPatch
from app.schemas.fhir.resources.invoice import Invoice, InvoicePatch
from app.schemas.fhir.resources.library import Library, LibraryPatch
from app.schemas.fhir.resources.linkage import Linkage, LinkagePatch
from app.schemas.fhir.resources.list_resource import List, ListPatch
from app.schemas.fhir.resources.location import Location, LocationPatch
from app.schemas.fhir.resources.measure import Measure, MeasurePatch
from app.schemas.fhir.resources.measure_report import MeasureReport, MeasureReportPatch
from app.schemas.fhir.resources.media import Media, MediaPatch
from app.schemas.fhir.resources.medication import Medication, MedicationPatch
from app.schemas.fhir.resources.medication_administration import (
    MedicationAdministration,
    MedicationAdministrationPatch,
)
from app.schemas.fhir.resources.medication_dispense import (
    MedicationDispense,
    MedicationDispensePatch,
)
from app.schemas.fhir.resources.medication_knowledge import (
    MedicationKnowledge,
    MedicationKnowledgePatch,
)
from app.schemas.fhir.resources.medication_request import (
    MedicationRequest,
    MedicationRequestPatch,
)
from app.schemas.fhir.resources.medication_statement import (
    MedicationStatement,
    MedicationStatementPatch,
)
from app.schemas.fhir.resources.message_header import MessageHeader, MessageHeaderPatch
from app.schemas.fhir.resources.nutrition_order import (
    NutritionOrder,
    NutritionOrderPatch,
)
from app.schemas.fhir.resources.observation import Observation, ObservationPatch
from app.schemas.fhir.resources.observation_definition import (
    ObservationDefinition,
    ObservationDefinitionPatch,
)
from app.schemas.fhir.resources.organization import Organization, OrganizationPatch
from app.schemas.fhir.resources.organization_affiliation import (
    OrganizationAffiliation,
    OrganizationAffiliationPatch,
)
from app.schemas.fhir.resources.patient import Patient, PatientPatch
from app.schemas.fhir.resources.payment_notice import PaymentNotice, PaymentNoticePatch
from app.schemas.fhir.resources.payment_reconciliation import (
    PaymentReconciliation,
    PaymentReconciliationPatch,
)
from app.schemas.fhir.resources.person import Person, PersonPatch
from app.schemas.fhir.resources.plan_definition import (
    PlanDefinition,
    PlanDefinitionPatch,
)
from app.schemas.fhir.resources.practitioner import Practitioner, PractitionerPatch
from app.schemas.fhir.resources.practitioner_role import (
    PractitionerRole,
    PractitionerRolePatch,
)
from app.schemas.fhir.resources.procedure import Procedure, ProcedurePatch
from app.schemas.fhir.resources.provenance import Provenance, ProvenancePatch
from app.schemas.fhir.resources.questionnaire import Questionnaire, QuestionnairePatch
from app.schemas.fhir.resources.questionnaire_response import (
    QuestionnaireResponse,
    QuestionnaireResponsePatch,
)
from app.schemas.fhir.resources.related_person import RelatedPerson, RelatedPersonPatch
from app.schemas.fhir.resources.request_group import RequestGroup, RequestGroupPatch
from app.schemas.fhir.resources.research_study import ResearchStudy, ResearchStudyPatch
from app.schemas.fhir.resources.research_subject import (
    ResearchSubject,
    ResearchSubjectPatch,
)
from app.schemas.fhir.resources.risk_assessment import (
    RiskAssessment,
    RiskAssessmentPatch,
)
from app.schemas.fhir.resources.schedule import Schedule, SchedulePatch
from app.schemas.fhir.resources.service_request import (
    ServiceRequest,
    ServiceRequestPatch,
)
from app.schemas.fhir.resources.slot import Slot, SlotPatch
from app.schemas.fhir.resources.specimen import Specimen, SpecimenPatch
from app.schemas.fhir.resources.specimen_definition import (
    SpecimenDefinition,
    SpecimenDefinitionPatch,
)
from app.schemas.fhir.resources.subscription import Subscription, SubscriptionPatch
from app.schemas.fhir.resources.substance import Substance, SubstancePatch
from app.schemas.fhir.resources.supply_delivery import (
    SupplyDelivery,
    SupplyDeliveryPatch,
)
from app.schemas.fhir.resources.supply_request import SupplyRequest, SupplyRequestPatch
from app.schemas.fhir.resources.task import Task, TaskPatch
from app.schemas.fhir.resources.vision_prescription import (
    VisionPrescription,
    VisionPrescriptionPatch,
)

__all__ = [
    "Account",
    "AccountPatch",
    "ActivityDefinition",
    "ActivityDefinitionPatch",
    "AdverseEvent",
    "AdverseEventPatch",
    "AllergyIntolerance",
    "AllergyIntolerancePatch",
    "Appointment",
    "AppointmentPatch",
    "AppointmentResponse",
    "AppointmentResponsePatch",
    "AuditEvent",
    "AuditEventPatch",
    "Basic",
    "BasicPatch",
    "BodyStructure",
    "BodyStructurePatch",
    "CarePlan",
    "CarePlanPatch",
    "CareTeam",
    "CareTeamPatch",
    "ChargeItem",
    "ChargeItemDefinition",
    "ChargeItemDefinitionPatch",
    "ChargeItemPatch",
    "Claim",
    "ClaimPatch",
    "ClaimResponse",
    "ClaimResponsePatch",
    "ClinicalImpression",
    "ClinicalImpressionPatch",
    "Communication",
    "CommunicationPatch",
    "CommunicationRequest",
    "CommunicationRequestPatch",
    "Composition",
    "CompositionPatch",
    "Condition",
    "ConditionPatch",
    "Consent",
    "ConsentPatch",
    "Contract",
    "ContractPatch",
    "Coverage",
    "CoverageEligibilityRequest",
    "CoverageEligibilityRequestPatch",
    "CoverageEligibilityResponse",
    "CoverageEligibilityResponsePatch",
    "CoveragePatch",
    "DetectedIssue",
    "DetectedIssuePatch",
    "Device",
    "DeviceMetric",
    "DeviceMetricPatch",
    "DevicePatch",
    "DeviceRequest",
    "DeviceRequestPatch",
    "DeviceUseStatement",
    "DeviceUseStatementPatch",
    "DiagnosticReport",
    "DiagnosticReportPatch",
    "DocumentManifest",
    "DocumentManifestPatch",
    "DocumentReference",
    "DocumentReferencePatch",
    "Encounter",
    "EncounterPatch",
    "Endpoint",
    "EndpointPatch",
    "EpisodeOfCare",
    "EpisodeOfCarePatch",
    "ExplanationOfBenefit",
    "ExplanationOfBenefitPatch",
    "FamilyMemberHistory",
    "FamilyMemberHistoryPatch",
    "Flag",
    "FlagPatch",
    "Goal",
    "GoalPatch",
    "Group",
    "GroupPatch",
    "HealthcareService",
    "HealthcareServicePatch",
    "ImagingStudy",
    "ImagingStudyPatch",
    "Immunization",
    "ImmunizationEvaluation",
    "ImmunizationEvaluationPatch",
    "ImmunizationPatch",
    "ImmunizationRecommendation",
    "ImmunizationRecommendationPatch",
    "InsurancePlan",
    "InsurancePlanPatch",
    "Invoice",
    "InvoicePatch",
    "Library",
    "LibraryPatch",
    "Linkage",
    "LinkagePatch",
    "List",
    "ListPatch",
    "Location",
    "LocationPatch",
    "Measure",
    "MeasurePatch",
    "MeasureReport",
    "MeasureReportPatch",
    "Media",
    "MediaPatch",
    "Medication",
    "MedicationAdministration",
    "MedicationAdministrationPatch",
    "MedicationDispense",
    "MedicationDispensePatch",
    "MedicationKnowledge",
    "MedicationKnowledgePatch",
    "MedicationPatch",
    "MedicationRequest",
    "MedicationRequestPatch",
    "MedicationStatement",
    "MedicationStatementPatch",
    "MessageHeader",
    "MessageHeaderPatch",
    "NutritionOrder",
    "NutritionOrderPatch",
    "Observation",
    "ObservationDefinition",
    "ObservationDefinitionPatch",
    "ObservationPatch",
    "Organization",
    "OrganizationAffiliation",
    "OrganizationAffiliationPatch",
    "OrganizationPatch",
    "Patient",
    "PatientPatch",
    "PaymentNotice",
    "PaymentNoticePatch",
    "PaymentReconciliation",
    "PaymentReconciliationPatch",
    "Person",
    "PersonPatch",
    "PlanDefinition",
    "PlanDefinitionPatch",
    "Practitioner",
    "PractitionerPatch",
    "PractitionerRole",
    "PractitionerRolePatch",
    "Procedure",
    "ProcedurePatch",
    "Provenance",
    "ProvenancePatch",
    "Questionnaire",
    "QuestionnairePatch",
    "QuestionnaireResponse",
    "QuestionnaireResponsePatch",
    "RelatedPerson",
    "RelatedPersonPatch",
    "RequestGroup",
    "RequestGroupPatch",
    "ResearchStudy",
    "ResearchStudyPatch",
    "ResearchSubject",
    "ResearchSubjectPatch",
    "RiskAssessment",
    "RiskAssessmentPatch",
    "Schedule",
    "SchedulePatch",
    "ServiceRequest",
    "ServiceRequestPatch",
    "Slot",
    "SlotPatch",
    "Specimen",
    "SpecimenDefinition",
    "SpecimenDefinitionPatch",
    "SpecimenPatch",
    "Subscription",
    "SubscriptionPatch",
    "Substance",
    "SubstancePatch",
    "SupplyDelivery",
    "SupplyDeliveryPatch",
    "SupplyRequest",
    "SupplyRequestPatch",
    "Task",
    "TaskPatch",
    "VisionPrescription",
    "VisionPrescriptionPatch",
]
