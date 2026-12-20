"""Documented whole-dwelling emission scenarios for the IS demonstration.

This module has the same parameter responsibility as the SF emission-parameter
module, with constants in place of a workbook/database ingestion stage. It does
not estimate fire frequency, assign wall-specific ventilation factors or fit a
sigmoid. The scenarios describe sensitivity, not probability bounds.

Parameter meanings
------------------
``combustion_completeness_factor`` (b) is the fraction of the initial inventory
carbon entering the assumed combustion carbon budget. ``CO2_emission_factor``
(p) is the fraction of that participating carbon allocated to CO2. Thus the
effective initial-stock carbon fraction is b*p; molecular conversion is a
separate 44/12 multiplier. Neither parameter is a kg-gas/kg-fuel yield.

Sources and limits
------------------
BHASMA, DOI 10.1021/acs.est.5c04682, supporting measurements: the 21 direct
combustion-efficiency (CE) values have mean 0.9493548, minimum 0.8710887 and
maximum 0.9787897. Rounded 0.95, 0.87 and 0.98 are used as provisional CO2
carbon-allocation surrogates. These are NOT MCE values or measurements of IS
whole-dwelling fires. The observed minimum/maximum are not population quantiles,
confidence limits or calibrated probabilities for IS fires. Transferring CE to
the participating-carbon allocation is an explicit modelling approximation.

Holder et al. (2023), DOI 10.1093/pnasnexus/pgad186, assume that 80% of the
combustible mass of destroyed structures is consumed. The central b=0.8 uses
that modelling precedent, with the additional assumption that carbon is
consumed in the same proportion as combustible mass. Selective combustion and
residual char can violate that approximation. b=0.4 and b=1.0 are sensitivity
assumptions retained from the SF entire-dwelling parameter range, not empirical
IS bounds. No measured mean consumption fraction is claimed.

CO is deliberately unestimated. Carbon not allocated to CO2 cannot all be
assigned to CO: it can include other gases, particles and residual carbon.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
import math
from numbers import Real
from typing import Iterable

from scripts.fire.emission_conversion_factors import C_TO_CO2


PARAMETER_METHOD_VERSION = "is_whole_dwelling_scenarios_v2"
BHASMA_DOI = "10.1021/acs.est.5c04682"
HOLDER_DOI = "10.1093/pnasnexus/pgad186"
BHASMA_CITATION_KEY = "RID2025"
HOLDER_CITATION_KEY = "HOL2023"

# The same catalogue fields used by the inventory input workbooks. The model's
# apply step registers these references in literature_sources. DOI identifiers
# are retained as canonical DOI links in the existing URL column; reports use
# citation_key rather than duplicating the full references beside the results.
EMISSION_LITERATURE = (
    {
        "citation_key": BHASMA_CITATION_KEY,
        "author": (
            "Ridgway, K.; Helfrich, A.; Cast, L.; Trujillo, M.; Medina, C.; "
            "Davis, A. Y.; Cleary, T. G.; Falkenstein-Smith, R. L.; "
            "Bryant, R. A.; Bundy, M. F.; Flynn, J.; Bond, T. C.; "
            "Borch, T.; L'Orange, C.; Jathar, S. H."
        ),
        "year": 2025,
        "title": (
            "Emissions from Structure Fires: Overview of BHASMA and Results for "
            "CO2 and Select Pollutants by Fuel, Combustion Mode, and Scale"
        ),
        "URL": f"https://doi.org/{BHASMA_DOI}",
    },
    {
        "citation_key": HOLDER_CITATION_KEY,
        "author": "Holder, A. L.; Ahmed, A.; Vukovich, J. M.; Rao, V.",
        "year": 2023,
        "title": (
            "Hazardous air pollutant emissions estimates from wildfires "
            "in the wildland urban interface"
        ),
        "URL": f"https://doi.org/{HOLDER_DOI}",
    },
)
BHASMA_CE_N = 21
BHASMA_CE_MEAN = 0.9493548
BHASMA_CE_MIN = 0.8710887
BHASMA_CE_MAX = 0.9787897

UNCERTAINTY_TYPE = "sensitivity_scenario_not_confidence_interval"
CO_STATUS = "not_estimated"

# These document the original source-supported/scenario-assumed reference
# values. Keep them independent of the editable DEFAULT_SCENARIOS below:
# changing a configured value must not silently change its source attribution.
# Each record is (scenario name, completeness reference, CO2 allocation reference).
REFERENCE_SCENARIO_VALUES = (
    ("lower", 0.4, 0.87),
    ("central", 0.8, 0.95),
    ("upper", 1.0, 0.98),
)


def _fraction(value: object, name: str) -> float:
    if (isinstance(value, bool) or not isinstance(value, Real)
            or not math.isfinite(value) or not 0 <= value <= 1):
        raise ValueError(f"{name} must be a finite number between 0 and 1.")
    return float(value)


@dataclass(frozen=True)
class EmissionScenario:
    """One fixed whole-dwelling sensitivity scenario, on a carbon mass basis."""

    name: str
    label: str
    combustion_completeness_factor: float
    char_formation_factor: float
    CO2_emission_factor: float
    notes: str | None = None

    def __post_init__(self) -> None:
        for field in ("name", "label"):
            value = getattr(self, field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"Scenario {field} must be a non-empty string.")
        for field in (
            "combustion_completeness_factor",
            "char_formation_factor",
            "CO2_emission_factor",
        ):
            object.__setattr__(self, field, _fraction(getattr(self, field), field))
        if self.notes is not None and not isinstance(self.notes, str):
            raise ValueError("Scenario notes must be text or None.")


DEFAULT_SCENARIOS = (    
    EmissionScenario(
        name="lower",
        label="Lower scenario",
        combustion_completeness_factor=0.4,
        char_formation_factor=1.0,
        CO2_emission_factor=0.87,
        notes="Lower sensitivity case; not a probable lower limit.",
    ),
    EmissionScenario(
        name="central",
        label="Central scenario",
        combustion_completeness_factor=0.8,
        char_formation_factor=1.0,
        CO2_emission_factor=0.95,
        notes="Central illustrative case; not a measured mean IS fire.",
    ),
    EmissionScenario(
        name="upper",
        label="Upper scenario",
        combustion_completeness_factor=1.0,
        char_formation_factor=1.0,
        CO2_emission_factor=0.98,
        notes="Upper sensitivity case; not the full-oxidation potential or a probable upper limit",
    ),    
)


def get_emission_scenarios() -> tuple[EmissionScenario, ...]:
    """Return valid configured lower, central and upper scenarios in order.

    Explicit custom scenarios passed to the calculation API remain unrestricted
    in name/order; this check protects the default report's three named cases.
    """
    scenarios = validate_scenarios(DEFAULT_SCENARIOS)
    if tuple(s.name for s in scenarios) != ("lower", "central", "upper"):
        raise ValueError("DEFAULT_SCENARIOS must contain lower, central, upper in that order.")
    effective = [
                    s.combustion_completeness_factor
                    * s.char_formation_factor
                    * s.CO2_emission_factor
                    for s in scenarios
                ]
    if any(a > b for a, b in zip(effective, effective[1:])):
        raise ValueError("Default effective CO2 fractions must be ordered lower <= central <= upper.")
    return scenarios


def validate_scenarios(
    scenarios: Iterable[EmissionScenario] | None = None,
) -> tuple[EmissionScenario, ...]:
    """Materialise an ordered non-empty set, rejecting ambiguous names."""
    result = get_emission_scenarios() if scenarios is None else tuple(scenarios)
    if not result:
        raise ValueError("At least one emission scenario is required.")
    names: set[str] = set()
    for scenario in result:
        if not isinstance(scenario, EmissionScenario):
            raise ValueError("Each scenario must be an EmissionScenario instance.")
        # Validate again at the API boundary, including deliberately altered instances.
        scenario.__post_init__()
        if scenario.name in names:
            raise ValueError(f"Duplicate emission scenario name: {scenario.name!r}.")
        names.add(scenario.name)
    return result


def parameter_signature(
    scenarios: Iterable[EmissionScenario] | None = None,
) -> str:
    """Return a stable SHA-256 over the ordered scenarios and model convention."""
    payload = {
        "method_version": PARAMETER_METHOD_VERSION,
        "C_TO_CO2": C_TO_CO2,
        "scenarios": [asdict(s) for s in validate_scenarios(scenarios)],
        "CO_status": CO_STATUS,
        "uncertainty_type": UNCERTAINTY_TYPE,
        "literature_sources": EMISSION_LITERATURE,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=True, allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def scenario_records(
    scenarios: Iterable[EmissionScenario] | None = None,
) -> list[dict]:
    """Return flat, spreadsheet-friendly parameter and source records.

    Compare each factor with the independent reference values, never with the
    editable defaults. Changing one factor removes only that factor's source
    attribution; an unchanged factor retains its documented basis.
    """
    records = []
    references = {name: (completeness, allocation)
                  for name, completeness, allocation in REFERENCE_SCENARIO_VALUES}
    for scenario in validate_scenarios(scenarios):
        reference = references.get(scenario.name)
        completeness_matches = (reference is not None
                                and scenario.combustion_completeness_factor == reference[0])
        allocation_matches = (reference is not None
                              and scenario.CO2_emission_factor == reference[1])
        if completeness_matches:
            completeness_basis = (
                "Holder et al. (2023) assume 80% combustible mass consumed in "
                "destroyed structures; adopted as 80% initial carbon with an "
                "additional proportional-consumption assumption. Not measured IS data."
                if scenario.name == "central" else
                "SF entire-dwelling sensitivity assumption (0.4 lower, 1.0 upper); "
                "not a measured IS carbon-consumption bound."
            )
        else:
            completeness_basis = (
                "User-supplied sensitivity assumption; source not established here. "
                "The configured completeness differs from the documented reference value."
            )
        if allocation_matches:
            statistic = {"lower": "minimum", "central": "mean", "upper": "maximum"}[scenario.name]
            allocation_basis = (
                f"Rounded BHASMA direct CE {statistic}, transferred as a CO2 "
                "participating-carbon allocation surrogate. n=21; mean=0.9493548; "
                "min=0.8710887; max=0.9787897. Not MCE, not IS calibration, and "
                "not a confidence interval."
            )
        else:
            allocation_basis = (
                "User-supplied carbon-allocation fraction; source not established here. "
                "The configured allocation differs from the documented reference value."
            )
        citation_keys = []
        if allocation_matches:
            citation_keys.append(BHASMA_CITATION_KEY)
        if completeness_matches and scenario.name == "central":
            citation_keys.append(HOLDER_CITATION_KEY)
        fraction = (
            scenario.combustion_completeness_factor
            * scenario.char_formation_factor
            * scenario.CO2_emission_factor
        )
        records.append({
            "scenario": scenario.name,
            "scenario_label": scenario.label,
            "combustion_completeness_factor": scenario.combustion_completeness_factor,
            "char_formation_factor": scenario.char_formation_factor,
            "CO2_emission_factor": scenario.CO2_emission_factor,
            "effective_CO2_carbon_fraction": fraction,
            "co2_kg_per_kgC": fraction * C_TO_CO2,
            "CO_emission_factor": None,
            "CO_status": CO_STATUS,
            "uncertainty_type": UNCERTAINTY_TYPE,
            "combustion_completeness_basis": completeness_basis,
            "CO2_emission_factor_basis": allocation_basis,
            "citation_key": ", ".join(citation_keys),
            "notes": scenario.notes,
        })
    return records
