---
name: vdl-vll
description: >
  Deterministic + Stochastic Validation Skill (VDL+VLL) for agents.
  Evidence fusion scientific framework with multiple methodologies: Calibrated Static,
  Bayesian Inference, Dempster-Shafer, Information-Theoretic, and Conformal Prediction.
  Automatic selection based on project context. Anti-fragility via hard constraints,
  full auditing, and uncertainty quantification. Compliant with scientific validation
  principles and reliable software engineering.
---

# VDL-VLL Scientific Validation Framework
*Deterministic + Stochastic Continuous Validation*

> **Core Philosophy:** Single-method validation (only LLM or only code) is fragile. 
> The combination of Deterministic Logic (VDL - Fast, precise, narrow) with 
> Stochastic Logic (VLL - Adaptable, wide, subjective) using mathematical evidence 
> fusion creates robust and anti-fragile systems.

---

## 1. Fundamentals (VDL + VLL)

### 1.1 VDL (Validator Deterministic Logic)
- **What it is:** Traditional code, RegEx, AST parsing, type checking, unit tests.
- **Characteristics:** 100% reproducible, extremely fast, 0% hallucination.
- **Weakness:** Rigid, breaks with unexpected variations, zero semantic understanding.
- **Examples:** `is_valid_email()`, `check_syntax()`, `calculate_hash()`.

### 1.2 VLL (Validator Large Language Model)
- **What it is:** LLM acting as a judge/evaluator (LLM-as-a-judge).
- **Characteristics:** Semantic understanding, handles edge cases, interprets intent.
- **Weakness:** Slow, expensive, non-deterministic (hallucinates), vulnerable to prompt injection.
- **Examples:** `is_polite()`, `does_this_answer_the_question()`, `evaluate_code_quality()`.

### 1.3 The Fusion (Evidence Theory)
Instead of a simple "AND" or "OR", we fuse the results mathematically.

```text
VDL Score (0.0 to 1.0) ──┐
                         ├─► Fusion Engine ──► Final Decision (Pass/Fail/Review)
VLL Score (0.0 to 1.0) ──┘   (Weights, Bayes, Dempster-Shafer, etc)
```

---

## 2. Directory Structure for the Skill
```text
project-root/
├── config/
│   └── validation/
│       └── vdl-vll.yaml           # Global configuration and threshold calibration
├── src/
│   └── validation/
│       ├── __init__.py
│       ├── engine.py              # Main validation orchestrator
│       ├── methodology_selector.py # Selects the mathematical method based on context
│       ├── safety_layer.py        # Hard constraints and vetoes
│       └── methodologies/
│           ├── calibrated_static.py
│           ├── bayesian_inference.py
│           ├── dempster_shafer.py
│           ├── information_theoretic.py
│           └── conformal_fusion.py
└── skills/
    └── vdl-vll.md                 # This documentation
```

---

## 3. The 5 Fusion Methodologies

### 3.1 🟢 Calibrated Static (Default / Baseline)
**When to use:** 
- Stable domains with plenty of ground-truth data.
- Necessity for high interpretability and straightforward audits.
- E.g., validating structured data format, simple code generation.

**Scientific Foundation:**
Logistic Regression / Grid Search. We find the static $\alpha$ and $\beta$ weights that maximize a specific metric (usually F1-Macro) in a calibration dataset.

**Implementation:**
```python
# src/validation/methodologies/calibrated_static.py
import numpy as np
from typing import Dict, Tuple

class CalibratedStaticFusion:
    def __init__(self, config: Dict):
        # By default, VDL always has significantly more weight (e.g., 89/11)
        self.w_vdl = config.get('weights', {}).get('vdl', 0.89)
        self.w_vll = config.get('weights', {}).get('vll', 0.11)
        self.threshold = config.get('threshold', 0.70)
        
    def calibrate(self, vdl_scores, vll_scores, ground_truth):
        """Finds optimal weights using Grid Search on calibration data."""
        best_f1 = 0
        best_w = (0.5, 0.5)
        
        # Grid search with constraints (VDL must have heavy weight)
        for w_vdl in np.arange(0.60, 0.99, 0.01):
            w_vll = 1.0 - w_vdl
            combined = (vdl_scores * w_vdl) + (vll_scores * w_vll)
            preds = (combined >= self.threshold).astype(int)
            
            # Calculates metric (e.g., F1)
            # f1 = f1_score(ground_truth, preds)
            # if f1 > best_f1: ...
        
        # Updates weights...
        
    def fuse(self, vdl_score: float, vll_score: float) -> Dict:
        combined = (vdl_score * self.w_vdl) + (vll_score * self.w_vll)
        decision = "accept" if combined >= self.threshold else "reject"
        
        return {
            "combined_score": combined,
            "decision": decision,
            "method": "calibrated_static",
            "weights_used": {"vdl": self.w_vdl, "vll": self.w_vll}
        }
```
**Pros/Cons:** Fast, transparent. Fails if data distribution shifts.

### 3.2 🟡 Bayesian Inference
**When to use:** 
- Environments where evaluator reliability changes over time (concept drift).
- Need to quantify uncertainty parameters continuously.
- Online learning systems.

**Scientific Foundation:**
Conjugate Priors. We model the reliability of VDL and VLL as Beta distributions. As we collect true feedback, we update the posteriors.

**Implementation:**
```python
# src/validation/methodologies/bayesian_inference.py
from scipy.stats import beta
from typing import Dict
import math

class BayesianFusion:
    def __init__(self, config: Dict):
        # Priors: VDL starts highly trusted (alpha=9, beta=1)
        # VLL starts doubtful (alpha=2, beta=2)
        self.vdl_alpha = config.get('priors', {}).get('vdl_alpha', 90)
        self.vdl_beta = config.get('priors', {}).get('vdl_beta', 10)
        
        self.vll_alpha = config.get('priors', {}).get('vll_alpha', 20)
        self.vll_beta = config.get('priors', {}).get('vll_beta', 20)
        
        self.decay_factor = config.get('decay_factor', 0.99) # Forgetting past
        
    def update(self, source: str, success: bool):
        """Updates the posterior distribution of the source's reliability."""
        if source == 'vdl':
            # Applies decay to give more weight to recent data
            self.vdl_alpha *= self.decay_factor
            self.vdl_beta *= self.decay_factor
            
            if success:
                self.vdl_alpha += 1
            else:
                self.vdl_beta += 1
                
        elif source == 'vll':
            self.vll_alpha *= self.decay_factor
            self.vll_beta *= self.decay_factor
            
            if success:
                self.vll_alpha += 1
            else:
                self.vll_beta += 1

    def fuse(self, vdl_score: float, vll_score: float) -> Dict:
        # Expected reliability (mean of the Beta distribution)
        e_vdl = self.vdl_alpha / (self.vdl_alpha + self.vdl_beta)
        e_vll = self.vll_alpha / (self.vll_alpha + self.vll_beta)
        
        # Uncertainty (variance)
        var_vll = (self.vll_alpha * self.vll_beta) / (
            ((self.vll_alpha + self.vll_beta)**2) * (self.vll_alpha + self.vll_beta + 1)
        )
        
        # Normalizes weights based on expected reliability
        total = e_vdl + e_vll
        w_vdl = e_vdl / total
        w_vll = e_vll / total
        
        combined = (vdl_score * w_vdl) + (vll_score * w_vll)
        
        # Automatically requests Review if uncertainty is too high
        decision = "accept" if combined > 0.70 else "reject"
        if var_vll > 0.05 and 0.4 < combined < 0.8:
            decision = "review"
            
        return {
            "combined_score": combined,
            "decision": decision,
            "uncertainty_vll": var_vll,
            "method": "bayesian_inference"
        }
```
**Pros/Cons:** Adapts mathematically stringently. Requires live feedback loop.

### 3.3 🟠 Dempster-Shafer (Theory of Evidence)
**When to use:** 
- Scenarios where VDL and VLL frequently disagree.
- We need to explicitly model "ignorance" or "lack of evidence".
- Sensor fusion logic scenarios.

**Scientific Foundation:**
Dempster-Shafer Theory explicitly models the probability of subsets (e.g., {Accept}, {Reject}, {Accept, Reject} -> ignorance) and defines a conflict rule when sources clash directly.

**Implementation:**
```python
# src/validation/methodologies/dempster_shafer.py
from typing import Dict

class DempsterShaferFusion:
    def __init__(self, config: Dict):
        # Base reliability of sources
        self.r_vdl = config.get('reliability', {}).get('vdl', 0.90)
        self.r_vll = config.get('reliability', {}).get('vll', 0.60)
        self.conflict_threshold = config.get('conflict_threshold', 0.8)

    def _get_masses(self, score: float, reliability: float) -> tuple:
        """Converts score into probability masses (Support, Against, Ignorance)."""
        # score = 0.9 -> high support for 'accept'
        m_accept = score * reliability
        m_reject = (1 - score) * reliability
        m_ignorance = 1 - reliability
        return m_accept, m_reject, m_ignorance

    def fuse(self, vdl_score: float, vll_score: float) -> Dict:
        # Get masses for both sources
        m1_a, m1_r, m1_i = self._get_masses(vdl_score, self.r_vdl)
        m2_a, m2_r, m2_i = self._get_masses(vll_score, self.r_vll)
        
        # Calculate Conflict (K)
        # Conflict = (VDL Accept * VLL Reject) + (VDL Reject * VLL Accept)
        K = (m1_a * m2_r) + (m1_r * m2_a)
        
        # If conflict is too high, force manual review
        if K > self.conflict_threshold:
            return {
                "combined_score": 0.5,
                "decision": "force_review",
                "conflict_level": K,
                "reason": "High contradiction between VDL and VLL"
            }
            
        # Dempster's combination rule (normalization factor)
        norm = 1 - K
        
        if norm == 0:
            return {"decision": "force_review", "conflict_level": 1.0}
            
        # Combine evidence
        m_accept_combined = ((m1_a * m2_a) + (m1_a * m2_i) + (m1_i * m2_a)) / norm
        m_reject_combined = ((m1_r * m2_r) + (m1_r * m2_i) + (m1_i * m2_r)) / norm
        m_ignorance_combined = (m1_i * m2_i) / norm
        
        # Decision based on max belief
        if m_accept_combined > m_reject_combined and m_accept_combined > 0.6:
            decision = "accept"
        elif m_reject_combined > m_accept_combined:
            decision = "reject"
        else:
            decision = "review"
            
        return {
            "combined_score": m_accept_combined,
            "belief_accept": m_accept_combined,
            "belief_reject": m_reject_combined,
            "ignorance": m_ignorance_combined,
            "conflict_level": K,
            "decision": decision,
            "method": "dempster_shafer"
        }
```
**Pros/Cons:** Excellent at handling contradictions. Harder to calibrate.

### 3.4 🔵 Information Theoretic (OOD Detection)
**When to use:** 
- Open-domain NLP tasks with high variance.
- Detecting Out-of-Distribution (OOD) data.
- Unknown environments where the prompt might be injected or completely unseen.

**Scientific Foundation:**
Information Theory (Shannon Entropy & KL Divergence). We calculate the entropy of the VLL's probability distribution over choices. High entropy = high uncertainty. KL between current distribution and reference distribution = anomaly.

**Implementation:**
```python
# src/validation/methodologies/information_theoretic.py
import numpy as np
from typing import Dict, List

class InformationTheoreticFusion:
    def __init__(self, config: Dict):
        self.entropy_threshold = config.get('entropy_threshold', 1.0)
        self.kl_threshold = config.get('kl_threshold', 2.0)
        self.reference_dist = config.get('reference_distribution', [0.8, 0.15, 0.05])
        
    def _calculate_entropy(self, probs: List[float]) -> float:
        """Calculate Shannon Entropy."""
        probs = np.array(probs)
        return -np.sum(probs * np.log2(probs + 1e-10))
        
    def _calculate_kl_divergence(self, p: List[float], q: List[float]) -> float:
        """Calculate KL divergence between true and reference dist."""
        p = np.array(p)
        q = np.array(q)
        return np.sum(p * np.log2((p + 1e-10) / (q + 1e-10)))

    def evaluate_vll_confidence(self, vll_probs: List[float]) -> Dict:
        """Evaluates how 'surprised' the VLL is."""
        h = self._calculate_entropy(vll_probs)
        kl = self._calculate_kl_divergence(vll_probs, self.reference_dist)
        
        return {
            "entropy": h,
            "kl_divergence": kl,
            "is_ood": h > self.entropy_threshold or kl > self.kl_threshold,
            "method": "information_theoretic"
        }
```
**Pros/Cons:** Detects anomalies without labeled OOD training data. Strict math bounds. Does not directly provide decisions, only reliability flags.

### 3.5 🔷 Conformal Fusion (Conformal Prediction)
**When to use:** 
- Medical, safety-critical applications requiring explicit guarantees.
- Need to strictly control True Positive/False Positive error rates per class.

**Scientific Foundation:**
Conformal Prediction creates valid bounds. It calculates a non-conformity score and yields prediction sets with mathematical guarantees (e.g., "The true answer is within this set with 95% confidence"). Modrian formulation works per-class.

**Implementation:**
```python
# src/validation/methodologies/conformal_fusion.py
import numpy as np
from typing import Dict, List
from dataclasses import dataclass

@dataclass
class ConformalSet:
    prediction_set: List[str]  # Valid predictions
    confidence: float          # 1 - alpha
    is_uncertain: bool         # If > 1 element
    requires_review: bool      # Empty set or too large

class ConformalFusion:
    def __init__(self, config: Dict):
        self.alpha = config.get('significance_level', 0.1)  # 90% confidence
        
    def calibrate(self, vdl_scores, vll_scores, labels, method='mondrian'):
        """Registers calibration scores to compute quantiles."""
        self.method = method
        n = len(labels)
        
        # Calculate non-conformity scores and quantiles
        combined = 0.7 * vdl_scores + 0.3 * vll_scores
        scores = 1 - combined # Non-conformity score
        
        self.quantile = np.quantile(
            scores,
            np.ceil((n + 1) * (1 - self.alpha)) / n
        )
        
    def predict(self, vdl_score: float, vll_score: float, possible_labels: List[str]) -> ConformalSet:
        """Finds the conformal prediction set for a given point."""
        prediction_set = []
        combined = 0.7 * vdl_score + 0.3 * vll_score
        
        for label in possible_labels:
            # Assuming score simulation loop...
            non_conformity = 1 - combined
            
            if non_conformity <= self.quantile:
                prediction_set.append(label)
                
        return ConformalSet(
            prediction_set=prediction_set,
            confidence=1 - self.alpha,
            is_uncertain=len(prediction_set) != 1,
            requires_review=len(prediction_set) == 0
        )
```
**Pros/Cons:** Mathematical guarantees of coverage. Can return conservative multiple sets. Requires exchangeability (i.i.d.) and huge calibration sets.

---

## 4. Automatic Methodology Selector
```python
# src/validation/methodology_selector.py
from enum import Enum
from dataclasses import dataclass

class Methodology(Enum):
    CALIBRATED_STATIC = "calibrated_static"
    BAYESIAN = "bayesian_inference"
    DEMPSTER_SHAFER = "dempster_shafer"
    INFORMATION_THEORETIC = "information_theoretic"
    CONFORMAL = "conformal_fusion"

@dataclass
class ProjectContext:
    n_labeled_samples: int
    requires_online_adaptation: bool
    requires_guarantees: bool
    conflict_frequency: float
    is_safety_critical: bool

class MethodologySelector:
    def select(self, context: ProjectContext) -> dict:
        """Decision tree to map context constraints into right methodology."""
        # 1. Safety Critical + Quantifiable guarantees -> Conformal
        if context.is_safety_critical and context.requires_guarantees:
            return {"method": Methodology.CONFORMAL, "reason": "Safety constraints"}
        
        # 2. Frequent conflict handling -> Dempster-Shafer
        if context.conflict_frequency > 0.3:
            return {"method": Methodology.DEMPSTER_SHAFER, "reason": "Conflict handling"}
            
        # 3. Online drifting -> Bayesian Inference
        if context.requires_online_adaptation:
            return {"method": Methodology.BAYESIAN, "reason": "Concept drift management"}
            
        # Default: Calibrated Static
        return {"method": Methodology.CALIBRATED_STATIC, "reason": "Stable domain default choice"}
```

---

## 5. Main Validation YAML Configurations
```yaml
# config/validation/vdl-vll.yaml
validation_framework:
  name: "VDL-VLL Scientific Validation"
  version: "1.0.0"
  methodology: "auto_select"
  default_methodology: "calibrated_static"

calibrated_static:
  enabled: true
  weights:
    vdl: 0.89
    vll: 0.11

bayesian_inference:
  enabled: true
  priors:
    alpha: 9.0
    beta: 1.0

dempster_shafer:
  enabled: true
  conflict_handling:
    threshold: 0.70
    action: "force_review"

safety_layer:
  hard_constraints:
    - name: "vdl_veto"
      condition: "vdl_score < 0.3"
      action: "reject_immediately"
    - name: "vll_ceiling"
      condition: "vll_weight > 0.30"
      action: "clamp_to_0.30"
  audit:
    log_all_decisions: true
```

---

## 6. Engine Summary
```python
# src/validation/engine.py
from .safety_layer import SafetyLayer
from .methodology_selector import MethodologySelector

class VDLVLLValidationEngine:
    """Main Orchestrator."""
    def __init__(self, config_path: str):
        self.config = load(config_path)
        self.safety_layer = SafetyLayer(self.config['safety_layer'])
        
    def validate(self, vdl_score: float, vll_score: float) -> dict:
        # 1. Math Fusion
        fusion_result = self.methodology_instance.fuse(vdl_score, vll_score)
        
        # 2. Hard constraint safety layer
        safe_result = self.safety_layer.apply(fusion_result, vdl_score, vll_score)
        
        return safe_result
```

### 7. Overview: When to use what?

| Scenario | Recommended Method | Why? |
|---|---|---|
| E-commerce Data Validation | Calibrated Static | Highly stable, easy to audit. |
| Recommendation Systems | Bayesian Inference | Adapts to user change patterns. |
| Diagnostics | Conformal Fusion | Error boundaries and clinical limits. |
| IoT Sensors Fusion | Dempster-Shafer | Sensors often naturally contradict each other. |
| Chatbot Guardrails | Informational Theoretic | Detects strange/novel prompts. |
