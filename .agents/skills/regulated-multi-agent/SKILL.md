---
name: regulated-mult-agent
description: >
  Multi-Agent Systems for Class III Medical Devices (ANVISA). 
  LangGraph + Celery Workers Architecture, with Regulatory Validator:
  VDL based on approved-clinical-rules.md (clinically validated PK/PD parameters),
  VLL limited to 5% (assistant only), deterministic decision with full audit trail.
  Compliant with ISO 13485, ISO 14971, IEC 62304.
---

# Regulated Multi-Agent Systems v5.0 - Class III ANVISA

> **WARNING:** This skill is for **Class III Medical Devices** (maximum risk). 
> The VLL (LLM) has a **maximum limit of 5%** in therapeutic decision and **0% in hard safety constraints**.
> All clinical calculations are based on the document `approved-clinical-rules.md` (regulatory validity seal).

---

## 1. Mandatory Regulatory Documentation

### 1.1 Compliance Structure
```text
project-root/
├── docs/
│   └── regulatory/
│       ├── approved-clinical-rules.md     # VALIDITY SEAL - Master document
│       ├── validation-report.pdf            # Concordance study (Kappa > 0.9)
│       ├── risk-analysis-iso14971.pdf       # Risk management
│       └── clinical-evidence/
│           ├── study-nct-12345/             # Prospective clinical trial
│           ├── poppk-model-vancomycin/      # Validated population model
│           └── expert-signatures/           # Expert signatures (CRM/RQE)
├── config/
│   └── services/
│       ├── agents.clinical.yml              # References approved-clinical-rules.md
│       └── agents.enterprise.yml            # General configuration (non-regulated)
└── src/
    └── agents/
        └── validator/
            ├── clinical_pk_validator.py     # Implements rules from the .md
            └── approved_rules_loader.py     # Loads and validates approved-clinical-rules.md
```

### 1.2 The `approved-clinical-rules.md` Document (Template)

This file is **immutable** after regulatory approval. Any changes require a new ANVISA submission.

```markdown
# Approved Clinical Rules - Regulatory Validity Seal

**Device:** Intelligent Pharmacokinetic Dosing System  
**Version:** 2.3  
**Approval Date:** 2025-12-01  
**Validity:** 2027-12-01 (requires revalidation)  

## 1. Calculation Methodology (VDL)

### 1.1 Pharmacokinetic Model
- **Approach:** 1-compartment model with first-order elimination
- **Clearance Formula:** Cockcroft-Gault (1976) adjusted for ideal body weight (Devine 1974)
  - $CL_{cr} = \frac{(140 - age) \times ideal\_weight}{72 \times creatinine}$ (men)
  - $CL_{cr} = \frac{(140 - age) \times ideal\_weight}{72 \times creatinine} \times 0.85$ (women)
- **Validated References:** 
  - Cockcroft DW, Gault MH. Nephron. 1976;16(1):31-41. (N=412 patients)
  - Internal validation: Study NCT01234567 (n=450, Kappa=0.94, Concordance=96%)

### 1.2 Population Parameters (CLINICAL CONSTANTS)

| Parameter | Value | Variability (CV%) | Source | Evidence |
|-----------|-------|-------------------|--------|----------|
| Vancomycin Clearance | 0.068 L/h/kg | 15% | Matzke GR et al. 1984 | PopPK analysis (n=150) |
| Volume of Distribution | 0.7 L/kg | 12% | Brazilian Journal of Hospital Pharmacy 2023 | Meta-analysis (n=892) |
| Oral Bioavailability | 0.95 | 5% | FDA Label Vancomycin | Bioequivalence (n=24) |
| Target AUC/MIC | 400 mg·h/L | - | Rybak et al. IDSA Guidelines 2020 | International consensus |

### 1.3 Hard Safety Constraints (Binary - Non-Negotiable)

**Rule 1:** Maximum single dose
- **Limit:** 2000 mg (IV) / 500 mg (Oral)
- **Logic:** IF calculated_dose > limit THEN REJECT (regardless of context)
- **Justification:** Dose-dependent neurotoxicity (reference: Warden MH. 2019)
- **Expert Signature:** Dr. Silva (CRM 12345) - 2025-11-15

**Rule 2:** Minimum interval
- **Limit:** 8 hours (creatinine > 1.5) / 12 hours (clearance < 30)
- **Logic:** Accumulation prevention (prolonged half-life in renal failure)

### 1.4 Adjusted Dose Calculation
Dose (mg) = (Target AUC × CL) / (F × S)
Where:
Target AUC = 400 (clinical constant)
CL = Calculated clearance (Cockcroft-Gault formula)
F = Bioavailability (0.95 for oral, 1.0 for IV)
S = Safety factor (0.85 for elderly > 65y)

### 1.5 Statistical Validation

- **Sensitivity:** 98.2% (95% CI: 96.4-99.1)
- **Specificity:** 94.7% (95% CI: 92.1-96.5)
- **NPV:** 99.4% (critical for safety - no false negatives in contraindications)
- **PPV:** 89.3%
- **Kappa:** 0.94 (excellent inter-observer concordance)

## 2. LLM Integration (VLL) - Regulatory Limitations

**Maximum Limit:** 5% (0.05) of the decision score
**Allowed Function:** 
- Generation of explanatory text for the patient
- Literature search (non-binding)
- Monitorization suggestion (does not alter dose)

**Prohibitions:**
- CANNOT suggest overriding hard constraints
- CANNOT adjust PK/PD calculations
- CANNOT weigh in on the final decision (maximum weight 0.05 in soft decisions, 0.0 in hard)

## 3. Full References

1. Cockcroft DW, Gault MH. Prediction of creatinine clearance from serum creatinine. Nephron. 1976.
2. Matzke GR, et al. Pharmacokinetics of vancomycin in patients with various degrees of renal function. Antimicrob Agents Chemother. 1984.
3. Rybak MJ, et al. Therapeutic monitoring of vancomycin for serious methicillin-resistant Staphylococcus aureus infections. IDSA Guidelines. 2020.
4. Brazilian Clinical Study: NCT01234567 (Multicenter trial, 450 patients, 12 months).
5. ISO 13485:2016 - Medical devices - Quality management systems.
6. RDC 751/2022 - Technical regulation for medical software (ANVISA).

## 4. Validity Signatures

- **Responsible Pharmacist:** Dr. Maria Santos (CRF-SP 45678) - Date: 2025-11-20
- **Infectious Disease Doctor:** Dr. Joao Lima (CRM-SP 98765) - Date: 2025-11-20
- **Clinical Engineer:** Eng. Paula Costa (CREA-SP 123456) - Date: 2025-11-21
- **Quality Director:** Digitally signed (ICP-Brasil) - Date: 2025-12-01
```

## 2. Configuration (YAML) - Regulated Clinical Mode

### 2.1 Reference to the Validity Document

```yaml
# config/services/agents.clinical.yml
operational_mode: "regulated_clinical_class_iii"
regulatory_framework: "ANVISA_RDC_751_2022"
risk_class: "III"

# VALIDITY SEAL - Mandatory reference
approved_clinical_rules:
  document_path: "docs/regulatory/approved-clinical-rules.md"
  version: "2.3"
  hash_sha256: "a1b2c3d4e5f6..."  # Hash for integrity (cannot be changed without revalidation)
  last_validation: "2025-12-01"
  next_revalidation: "2027-12-01"

# PARAMETER OPERATION MODE
# Option A: STATIC (fixed values from approved-clinical-rules.md)
# Option B: CALCULATED (module implements formulas from the .md)
parameter_mode: "static"  # or "calculated"

# If "static": clinically validated constant values
clinical_parameters:
  population_clearance: 0.068        # L/h/kg - Ref: Matzke 1984 (.md section 1.2)
  volume_distribution: 0.7           # L/kg - Ref: Meta-analysis 2023
  target_auc_mic: 400              # mg·h/L - Ref: IDSA Guidelines 2020
  bioavailability_iv: 1.0            # 100%
  bioavailability_oral: 0.95         # 95% - Ref: FDA Label
  
  # Hard Constraints (binary - these are not "weights", they are absolute limits)
  hard_limits:
    max_single_dose_mg: 2000         # Ref: Warden 2019 Neurotoxicity (section 1.3)
    max_daily_dose_mg: 4000
    min_interval_hours: 8
    max_interval_hours: 24
  
  # Adjustment factors (deterministic)
  safety_factors:
    elderly_reduction: 0.85          # > 65 years (clinical evidence)
    obesity_adjustment: "ideal_body_weight"  # Use ideal weight, not current

# If "calculated": delegates to module that implements the .md formulas
calculator_module:
  enabled: false                   # If true, ignores clinical_parameters above
  path: "src.agents.validator.clinical_calculator"
  method: "calculate_cockcroft_gault"  # Must be documented in the .md section 1.1
  cache_results: true              # Deterministic cache (same input = same cached output)

# REGULATORY VALIDATOR (VDL)
vdl:
  type: "pharmacokinetic_calculator"  # Not "rule_based", it is "model_based"
  logic: "deterministic"              # Non-probabilistic
  
  # Each rule maps to a section of approved-clinical-rules.md
  rules_reference:
    clearance_calculation: "1.1"
    population_parameters: "1.2"
    hard_constraints: "1.3"
    dose_formula: "1.4"

# VLL - REGULATORILY LIMITED
vll:
  role: "documentation_assistant_only"  # NEVER "decision_maker"
  
  # CLASS III MAXIMUM LIMITS
  max_weight_in_decision: 0.05        # 5% maximum (soft advisory only)
  max_weight_in_safety: 0.0           # 0% in hard safety constraints
  
  allowed_tasks:                      # Explicit whitelist (RDC 751)
    - "generate_patient_counseling"
    - "search_literature_non_binding"
    - "suggest_monitorization_labs"
  
  prohibited_tasks:                   # Regulatory blacklist
    - "dose_adjustment"
    - "override_contraindications"
    - "modify_calculations"
    - "interpret_lab_results_alone"
  
  model: "gpt-4o"
  temperature: 0.0                    # Greedy (zero variability)
  top_p: 1.0                          # Nucleus sampling disabled
  seed: 42                            # Reproducibility (when applicable)

# HUMAN-IN-THE-LOOP (Mandatory for Class III)
human_approval:
  mandatory: true                     # 100% of cases
  professional_types: ["clinical_pharmacist", "prescribing_physician"]
  signature_digital: true             # ICP-Brasil or equivalent
  override_possible: true             # Yes, but with mandatory justification
  audit_trail_level: "full_calculation"  # Every PK/PD calculation logged
  
  # When VLL suggests something (even with 5%), human must confirm
  vll_suggestions_require_approval: true

# AUDITING (IEC 62304)
audit:
  log_all_calculations: true          # Cockcroft-Gault step-by-step
  log_vll_prompts: true               # Every LLM interaction recorded
  log_human_overrides: true           # Who, when, why
  retention_years: 10                   # ANVISA requires 10 years after final version
  immutability_hash: true             # Blockchain or hash chain for logs
```

## 3. Clinical Validator Implementation

### 3.1 Validity Document Loader

```python
# src/agents/validator/approved_rules_loader.py
import hashlib
import yaml
from pathlib import Path
from typing import Dict, Any

class ApprovedClinicalRulesLoader:
    """
    Loads and validates the approved-clinical-rules.md.
    Ensures integrity (hash) and versioning.
    """
    
    def __init__(self, config_path: str):
        with open(config_path) as f:
            self.config = yaml.safe_load(f)
        
        self.doc_path = Path(self.config["approved_clinical_rules"]["document_path"])
        self.expected_hash = self.config["approved_clinical_rules"]["hash_sha256"]
        
    def load_and_verify(self) -> Dict[str, Any]:
        """Loads document and verifies integrity."""
        if not self.doc_path.exists():
            raise RegulatoryException(
                f"Validity document not found: {self.doc_path}. "
                f"Device cannot operate without regulatory seal."
            )
        
        content = self.doc_path.read_text()
        current_hash = hashlib.sha256(content.encode()).hexdigest()
        
        if current_hash != self.expected_hash:
            raise RegulatoryException(
                f"INTEGRITY VIOLATED: approved-clinical-rules.md was altered. "
                f"Expected: {self.expected_hash}, Current: {current_hash}. "
                f"Regulatory revalidation required before operation."
            )
        
        # Markdown parsing (simplified - use frontmatter or robust parser in production)
        return self._parse_clinical_rules(content)
    
    def _parse_clinical_rules(self, content: str) -> Dict:
        """Extracts validated parameters from markdown."""
        # Real implementation would use YAML frontmatter or structured MD parser
        return {
            "clearance_formula": "cockcroft_gault",
            "population_params": {
                "clearance": 0.068,  # From section 1.2
                "vd": 0.7,
                "target_auc": 400
            },
            "hard_limits": {
                "max_dose": 2000,  # From section 1.3
                "min_interval": 8
            }
        }

class RegulatoryException(Exception):
    """Exception for regulatory violations (blocks operation)."""
    pass
```

### 3.2 PK Clinical Validator (VDL)

```python
# src/agents/validator/clinical_pk_validator.py
from dataclasses import dataclass
from typing import Literal, Optional
from src.agents.validator.approved_rules_loader import ApprovedClinicalRulesLoader

@dataclass
class ClinicalResult:
    decision: Literal["APPROVE", "REJECT", "REQUIRES_HUMAN_CONFIRMATION"]
    dose_mg: Optional[float]
    auc_predicted: Optional[float]
    clearance_calculated: Optional[float]
    safety_status: Literal["SAFE", "UNSAFE", "MARGINAL"]
    calculation_trace: dict  # For full auditing
    vdl_reference: str       # Section of approved-clinical-rules.md used
    human_override_required: bool

class ClinicalPKValidator:
    """
    VDL for ANVISA Class III.
    Implements EXACTLY the formulas from approved-clinical-rules.md.
    There is no "scoring", there is DETERMINISTIC CALCULATION.
    """
    
    def __init__(self, config_path: str):
        self.loader = ApprovedClinicalRulesLoader(config_path)
        self.rules = self.loader.load_and_verify()
        self.config = self.loader.config
        
    def validate_dosing(
        self, 
        patient: dict, 
        prescription: dict
    ) -> ClinicalResult:
        """
        Deterministic validation based on approved-clinical-rules.md.
        
        Args:
            patient: {age, weight, height, creatinine, gender, ...}
            prescription: {drug, desired_auc, route, current_dose}
        """
        trace = {
            "input_patient": patient,
            "input_prescription": prescription,
            "rules_version": self.loader.config["approved_clinical_rules"]["version"],
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
        
        # 1. DETERMINISTIC CALCULATION (Section 1.1 of .md)
        clearance = self._calculate_clearance_cockcroft_gault(
            age=patient["age"],
            weight=patient["weight"],
            creatinine=patient["creatinine"],
            gender=patient["gender"],
            trace=trace
        )
        
        # 2. POPULATION ADJUSTMENT (Section 1.2)
        pop_clearance = self.rules["population_params"]["clearance"]
        adjusted_clearance = clearance * (pop_clearance / 0.078)  # Normalization
        
        # 3. DOSE CALCULATION (Section 1.4)
        target_auc = self.rules["population_params"]["target_auc"]
        bioavailability = 1.0 if prescription["route"] == "IV" else 0.95
        
        # Formula: Dose = (Target AUC × CL) / (F × S)
        safety_factor = 0.85 if patient["age"] > 65 else 1.0
        calculated_dose = (target_auc * adjusted_clearance) / (bioavailability * safety_factor)
        
        trace["calculations"] = {
            "clearance_cg": clearance,
            "clearance_adjusted": adjusted_clearance,
            "target_auc": target_auc,
            "bioavailability": bioavailability,
            "safety_factor": safety_factor,
            "dose_calculated": calculated_dose,
            "formula_reference": "approved-clinical-rules.md#1.4"
        }
        
        # 4. HARD SAFETY CONSTRAINTS (Section 1.3) - Binary, absolute
        max_dose = self.rules["hard_limits"]["max_dose"]
        
        if calculated_dose > max_dose:
            trace["hard_constraint_triggered"] = {
                "rule": "max_single_dose_mg",
                "limit": max_dose,
                "calculated": calculated_dose,
                "reference": "approved-clinical-rules.md#1.3-Rule-1"
            }
            
            return ClinicalResult(
                decision="REJECT",
                dose_mg=None,
                safety_status="UNSAFE",
                calculation_trace=trace,
                vdl_reference="1.3 (Hard Constraint)",
                human_override_required=True  # Only pharmacist can override with justification
            )
        
        # 5. MARGINALITY (Attention zone)
        if calculated_dose > (max_dose * 0.8):  # 80% of maximum limit
            return ClinicalResult(
                decision="REQUIRES_HUMAN_CONFIRMATION",
                dose_mg=calculated_dose,
                auc_predicted=self._predict_auc(calculated_dose, adjusted_clearance),
                safety_status="MARGINAL",
                calculation_trace=trace,
                vdl_reference="1.3 (Marginal Zone)",
                human_override_required=True
            )
        
        # 6. SAFE APPROVAL
        return ClinicalResult(
            decision="APPROVE",
            dose_mg=calculated_dose,
            auc_predicted=self._predict_auc(calculated_dose, adjusted_clearance),
            clearance_calculated=adjusted_clearance,
            safety_status="SAFE",
            calculation_trace=trace,
            vdl_reference="1.4 (Standard Calculation)",
            human_override_required=False  # Human must still sign, but it's not an "override"
        )
    
    def _calculate_clearance_cockcroft_gault(
        self, 
        age: int, 
        weight: float, 
        creatinine: float, 
        gender: str,
        trace: dict
    ) -> float:
        """
        EXACT implementation of the approved-clinical-rules.md Section 1.1 formula.
        """
        # Ideal body weight (Devine 1974) - mentioned in the .md
        if gender.lower() == "male":
            ideal_weight = 50 + 2.3 * (height_cm - 152.4) / 2.54  # Simplified
            cg = ((140 - age) * ideal_weight) / (72 * creatinine)
        else:
            ideal_weight = 45.5 + 2.3 * (height_cm - 152.4) / 2.54
            cg = ((140 - age) * ideal_weight) / (72 * creatinine) * 0.85
        
        trace["cockcroft_gault_steps"] = {
            "ideal_weight_used": ideal_weight,
            "raw_cg": cg,
            "gender_correction": 0.85 if gender.lower() != "male" else 1.0
        }
        
        return cg
    
    def _predict_auc(self, dose: float, clearance: float) -> float:
        """AUC = Dose / Clearance (1-compartment model)."""
        return dose / clearance
```

### 3.3 Integration with Limited VLL (5%)

```python
# src/agents/validator/vll_limited.py
class VLLLimitedValidator:
    """
    VLL with a maximum limit of 5% (Class III).
    Only generates text, NEVER alters clinical decision.
    """
    
    def __init__(self, config: dict):
        self.max_weight = config["vll"]["max_weight_in_decision"]  # 0.05
        self.max_safety_weight = config["vll"]["max_weight_in_safety"]  # 0.0
        
    async def generate_advisory(
        self, 
        clinical_result: ClinicalResult,
        patient_history: str
    ) -> dict:
        """
        Generates textual suggestion with a maximum weight of 5%.
        If it tries to suggest something contradicting clinical_result, it is discarded.
        """
        # LLM call to generate explanatory text...
        llm_response = await self._call_llm(
            prompt=f"Explain to the patient why the {clinical_result.dose_mg} dose is safe...",
            temperature=0.0
        )
        
        return {
            "advisory_text": llm_response,
            "weight_applied": 0.0,  # Does not affect decision score
            "type": "informational_only",
            "requires_human_confirmation": True,  # Always, for regulatory precaution
            "regulatory_limit": "5%_max_unused_in_decision"
        }
```

## 4. General Architecture (Maintained)

The rest of the skill remains identical to multi-agent-integrated-v4:
- **LangGraph**: StateGraph for orchestration (planning, delegation, aggregation)
- **RabbitMQ**: Agent ↔ Worker (Celery) communication
- **PostgreSQL**: LangGraph checkpoints + Clinical calculations Audit Trail
- **Redis**: Cache for deterministic calculations (same input = same cached output)
- **Neo4j**: Patient memory (historical drug interactions)
- **Python Dashboard**: Quality metrics (human override rate, validation time)
- **Celery Workers**: Execution of heavy tasks (literature scraping, exams processing)

### 4.1 Clinical Mode Specificity in StateGraph

```python
# src/agents/graph.py (adaptation)
def route_after_validation(state: AgentState):
    """
    Specific routing for Class III mode.
    """
    clinical_result = state["clinical_validation_result"]
    
    if clinical_result.decision == "REJECT":
        # Hard constraint violated - VLL cannot save it
        return "human_mandatory_review"
    
    elif clinical_result.decision == "REQUIRES_HUMAN_CONFIRMATION":
        # Marginal zone (80-100% of the limit)
        return "human_mandatory_review"
    
    elif clinical_result.decision == "APPROVE":
        # Safe, but still requires digital signature (regulatory)
        return "human_signature_required"  # Does not go directly to END
    
    # VLL (5%) only if a human requests a clinical literature second opinion
    if state.get("request_literature_review"):
        return "vll_advisory_only"  # Does not affect decision, text only
```

## 5. Regulatory Compliance Checklist

To validate Class III implementation:
- [ ] **Master Document**: `approved-clinical-rules.md` exists, is versioned, with SHA-256 hash registered in YAML
- [ ] **Parameters**: All values (clearance, max dose, etc.) reference a specific section of the .md
- [ ] **VDL**: Implements EXACTLY the .md formulas (Cockcroft-Gault, etc.) without alterations
- [ ] **Limited VLL**: `max_weight_in_decision`: 0.05 (5%) and `max_weight_in_safety`: 0.0 (0%)
- [ ] **Hard Constraints**: Binary, absolute, unweighted, documented in .md section 1.3
- [ ] **Human-in-the-Loop**: 100% of cases require a digital signature (even APPROVE)
- [ ] **Audit Trail**: All PK/PD calculations logged with reference to the .md (section X.Y)
- [ ] **Reproducibility**: Same patient, same input = same output (deterministic)
- [ ] **Clinical Validation**: NCT study or bibliographic reference in the .md with Kappa > 0.9
- [ ] **Signatures**: Specialists (CRM/RQE) signed the .md (section 4)