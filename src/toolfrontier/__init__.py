"""Execution grounded tool discovery."""

from .alias_report import AliasReport, alias_report
from .approval_load import ApprovalLoadReport, approval_load_report
from .capability_adoption import (
    CapabilityAdoptionReport,
    capability_adoption_report,
)
from .capability_risk import CAPABILITIES, CapabilityRisk, approval_queue, score_tool, score_tools
from .catalog_churn import CatalogChurnReport, catalog_churn_report
from .catalog_snapshot import (
    CatalogSnapshot,
    SnapshotDiff,
    SnapshotEntry,
    ToolChange,
    diff_snapshots,
    snapshot_catalog,
)
from .core import (
    RISKS,
    BudgetDiscovery,
    Catalog,
    CatalogPage,
    Discovery,
    InputSource,
    Plan,
    PlanExplanation,
    RejectedAlternative,
    StepExplanation,
    Tool,
    TriageReport,
    discover,
    discover_within_budget,
    evaluate,
    evaluate_budget_discovery,
    explain_plan,
    list_tools,
    plan,
    triage_report,
)
from .duplicate_profiles import (
    DuplicateProfileReport,
    ProfileGroup,
    duplicate_profile_report,
)
from .plan_cost import PlanCostReport, PlanStepCost, plan_cost_report
from .plan_risk import PlanRiskReport, plan_risk_report
from .policy_bundle import (
    PolicyBundle,
    PolicyDiff,
    PolicyEntry,
    build_policy_bundle,
    critical_in_allow,
    diff_policy_bundles,
    validate_policy_bundle,
)
from .policy_coverage import CoverageReport, policy_coverage
from .risk_distribution import RiskDistributionReport, risk_distribution_report
from .unknown_tools import UnknownToolReport, unknown_tool_report

__all__ = [
    "CAPABILITIES",
    "RISKS",
    "CapabilityRisk",
    "AliasReport",
    "ApprovalLoadReport",
    "BudgetDiscovery",
    "CapabilityAdoptionReport",
    "CatalogChurnReport",
    "CatalogSnapshot",
    "Catalog",
    "CoverageReport",
    "CatalogPage",
    "Discovery",
    "DuplicateProfileReport",
    "InputSource",
    "Plan",
    "PlanCostReport",
    "PlanRiskReport",
    "PlanExplanation",
    "PlanStepCost",
    "PolicyBundle",
    "PolicyDiff",
    "PolicyEntry",
    "ProfileGroup",
    "RiskDistributionReport",
    "RejectedAlternative",
    "SnapshotDiff",
    "SnapshotEntry",
    "StepExplanation",
    "Tool",
    "ToolChange",
    "TriageReport",
    "alias_report",
    "approval_load_report",
    "approval_queue",
    "build_policy_bundle",
    "critical_in_allow",
    "diff_policy_bundles",
    "diff_snapshots",
    "discover",
    "duplicate_profile_report",
    "risk_distribution_report",
    "discover_within_budget",
    "evaluate",
    "evaluate_budget_discovery",
    "explain_plan",
    "list_tools",
    "plan",
    "plan_cost_report",
    "plan_risk_report",
    "policy_coverage",
    "score_tool",
    "score_tools",
    "capability_adoption_report",
    "catalog_churn_report",
    "snapshot_catalog",
    "validate_policy_bundle",
    "triage_report",
    "UnknownToolReport",
    "unknown_tool_report",
]
__version__ = "0.1.0"
