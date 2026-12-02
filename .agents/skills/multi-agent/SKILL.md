---
name: multi-agent
description: >
  Multi-Agent Systems skill with Agentic Architecture (Orchestrator → Executors → Validator → Feedback).
  Standard LangGraph structure. Integration with vdl-vll.md skill for validation layer (VDL+VLL).
  NOTE: Does not implement weight calculation - consumes via interface src/agents/validator/interface.py.
---

# Multi-Agent Systems - Agentic Architecture

> **Architecture:** Orchestrator → Executor Agents → Validator (VDL+VLL via external skill) → Feedback Agent → Loop.
> 
> **Integration:** The Validation layer (Validator Agent) consumes the **vdl-vll.md** skill via interface.
> This skill DOES NOT contain the logic for the 0.89/0.11 weights or Bayesian methodology - that is in the vdl-vll.md skill.

---

## 1. Agentic Architecture (Original)
```text
┌─────────────────────────────────────────────────────────────┐
│  USER / SYSTEM (Input)                                      │
└──────────────┬──────────────────────────────────────────────┘
               │
               ▼
┌──────────────────────────────────────────────┐
│  ORCHESTRATOR AGENT                          │  ← Decomposes, Delegates, Aggregates
│  (src/agents/orchestrator/)                  │
└──────────────┬───────────────────────────────┘
               │ Delegates to Executors
               ▼
┌──────────────────────────────────────────────┐
│  EXECUTOR AGENTS                             │  ← Execute specific tasks
│  (src/agents/executors/)                     │
│  - ResearchAgent                             │
│  - CodeAgent                                 │
│  - AnalysisAgent                             │
└──────┬───────────────────────────────────────┘
               │ Returns result
               ▼
┌──────────────────────────────────────────────┐
│  VALIDATOR AGENT                             │  ← Consumes vdl-vll.md skill
│  (src/agents/validator/)                     │
│  ┌───────────────────────────────┐           │
│  │  Interface: vdl-vll.md        │           │  ← Imports via interface.py
│  │  - VDL (Deterministic)        │           │
│  │  - VLL (Stochastic)           │           │
│  │  - Fusion (Weights defined    │           │
│  │    in the external skill)     │           │
│  └───────────────────────────────┘           │
└──────┬───────────────────────────────────────┘
               │ Score + Pass/Fail
               ▼
┌──────────────────────────────────────────────┐
│  DECISION                                    │
│  Pass? → Aggregation/Return                  │
│  Fail? → Feedback Agent                      │
└──────────────┬───────────────────────────────┘
               │
               ▼
┌──────────────────────────────────────────────┐
│  FEEDBACK AGENT                              │  ← Diagnosis and re-execution
│  (src/agents/feedback/)                      │
└──────────────┬───────────────────────────────┘
               │ Generates guidance
               └────────────────────────────────┐
                                                │
               ┌────────────────────────────────┘
               ▼
┌──────────────────────────────────────────────┐
│  RE-EXECUTION (Executor with context)        │
└──────────────────────────────────────────────┘
```

---

## 2. Folder Structure (Original Agentic + Interface)
```text
project-root/
├── config/
│   ├── agents.yaml                    # Agent configs (temperature, models)
│   └── validation/                      # vdl-vll.md skill configs (reference)
│       └── weights.yaml                 # VDL/VLL Weights (0.89/0.11) - CONSUMED by external skill
├── src/
│   ├── agents/                          # AGENTIC LAYER
│   │   ├── orchestrator/
│   │   │   └── agent.py                 # Planning and delegation
│   │   ├── executors/
│   │   │   ├── research_agent.py
│   │   │   └── code_agent.py
│   │   ├── validator/                   # VALIDATION LAYER (consumes external skill)
│   │   │   ├── agent.py                 # Orchestrates VDL+VLL via interface
│   │   │   ├── interface.py             # ← ADAPTER for vdl-vll.md skill
│   │   │   └── external_skill_loader.py # Loads vdl-vll.md
│   │   ├── feedback/
│   │   │   └── agent.py                 # Failure diagnosis
│   │   ├── graph.py                     # LangGraph StateGraph
│   │   └── state.py                     # AgentState
│   └── validation_skill_interface/      # INTERFACE (bridge to vdl-vll.md skill)
│       └── __init__.py
├── docs/
│   └── modules/
│       ├── agents.md                    # This skill (orchestration)
│       └── validation-integration.md      # NOTE: See vdl-vll.md skill
└── skills/                              # Skills folder (separated)
    └── vdl-vll.md                       # Validation skill (implements weights, methodology)
```

---

## 3. Surgical Adjustment: Validator consumes vdl-vll.md skill

### 3.1 Interface (Adapter)

```python
# src/agents/validator/interface.py
"""
Interface to consume the vdl-vll.md skill.
This multi-agent skill DOES NOT IMPLEMENT validation - it only consumes it.
"""

from typing import Protocol, Tuple, Dict

class VDLVLLSkillProtocol(Protocol):
    """
    Protocol that the vdl-vll.md skill must implement.
    """
    def calculate_fusion(self, vdl_score: float, vll_score: float) -> Tuple[float, str]:
        """Returns (combined_score, explanation)."""
        ...
    
    def get_vdl_rules(self) -> Dict:
        """Returns deterministic rules."""
        ...
    
    def get_thresholds(self) -> Dict[str, float]:
        """Returns thresholds (high: 0.85, acceptable: 0.70, etc)."""
        ...

class ValidationInterface:
    """
    Adapter that imports the vdl-vll.md skill.
    If the skill is not available, it fails explicitly.
    """
    
    def __init__(self):
        try:
            # External skill import (vdl-vll.md)
            from skills.vdl_vll import ValidationEngine
            self.engine = ValidationEngine()
        except ImportError:
            raise RuntimeError(
                "Skill vdl-vll.md not found. "
                "Install it in skills/vdl-vll.md to enable validation."
            )
    
    def fuse(self, vdl_result, vll_result) -> Tuple[float, str, bool]:
        """
        Consumes the external skill for fusion.
        Returns: (combined_score, explanation, is_acceptable)
        """
        score, explanation = self.engine.calculate_fusion(
            vdl_score=vdl_result.score,
            vll_score=vll_result.score
        )
        
        thresholds = self.engine.get_thresholds()
        is_acceptable = score >= thresholds.get("acceptable", 0.70)
        
        return score, explanation, is_acceptable
```

### 3.2 Validator Agent (using interface)

```python
# src/agents/validator/agent.py
from src.agents.base_agent import BaseAgent
from src.agents.validator.interface import ValidationInterface  # ← External skill
from src.state import AgentState, ValidationResult

class ValidatorAgent(BaseAgent):
    def __init__(self):
        super().__init__(name="validator")
        # Consumes external skill - does not implement weights internally
        self.validation_interface = ValidationInterface()
    
    async def validate(self, state: AgentState) -> dict:
        """Validation via external vdl-vll.md skill."""
        task_id = state["current_subtask_id"]
        task = next((t for t in state["plan"] if t["id"] == task_id), None)
        
        # 1. Compute VDL (local deterministic rules - can come from external skill)
        vdl_result = self._compute_vdl(task, state)
        
        # 2. Compute VLL (LLM judge)
        vll_result = await self._compute_vll(task, state)
        
        # 3. FUSION via external skill (vdl-vll.md)
        combined_score, explanation, is_acceptable = self.validation_interface.fuse(
            vdl_result, vll_result
        )
        
        self.log(f"Fusion via vdl-vll.md: {combined_score:.2f} - {explanation[:50]}...")
        
        # Update state
        validation_results = state.get("validation_results", {})
        validation_results[task_id] = ValidationResult(
            vdl_passed=vdl_result.passed,
            vll_passed=vll_result.passed,
            combined_score=combined_score,
            is_acceptable=is_acceptable,
            fusion_explanation=explanation,  # From external skill
            methodology_ref="skills/vdl-vll.md"  # Traceability
        )
        
        # Update plan
        plan = state["plan"]
        for t in plan:
            if t["id"] == task_id:
                t["confidence_score"] = combined_score
                t["status"] = "completed" if is_acceptable else "pending"
                if not is_acceptable:
                    t["retry_count"] += 1
        
        return {
            "validation_results": validation_results,
            "plan": plan
        }
    
    def _compute_vdl(self, task, state):
        """VDL can be implemented locally or delegated to external skill."""
        # Option A: Use rules from external skill
        rules = self.validation_interface.engine.get_vdl_rules()
        # ... apply rules ...
        return vdl_result
    
    async def _compute_vll(self, task, state):
        """VLL is executed locally (LLM call) but scores are interpreted by external skill."""
        # ... call LLM ...
        return vll_result
```

## 4. Configuration (Reference to external skill)

```yaml
# config/agents.yaml
# Configuration for the AGENTIC LAYER (orchestration)

orchestrator:
  model: "gpt-5-mini"
  temperature: 0.1

executors:
  research:
    model: "gpt-5-mini"
    temperature: 0.2

validator:
  # NOTE: Weights and methodology ARE NOT here.
  # They are in skills/vdl-vll.md (config/validation/weights.yaml)
  external_skill: "vdl-vll.md"
  interface_path: "src/agents/validator/interface.py"

feedback:
  model: "gpt-5-mini"
  temperature: 0.2
```

```yaml
# config/validation/weights.yaml
# This file is CONSUMED by the vdl-vll.md skill (not by this skill directly)
# It's only here for reference/documentation purposes

validation:
  vdl_weight: 0.89
  vll_weight: 0.11
  methodology: "static_calibrated"  # or "bayesian"
  reference: "skills/vdl-vll.md/docs/methodology.md"
```

## 5. Integration Documentation

```markdown
# docs/modules/validation-integration.md

# Integration with Validation (VDL + VLL)

## IMPORTANT NOTE

This skill (`multi-agent`) **DOES NOT IMPLEMENT** the VDL/VLL validation logic.

Validation is the responsibility of the **`vdl-vll.md`** skill, located at `skills/vdl-vll.md`.

## How it works

1. **Orchestrator** (this skill) decomposes and delegates
2. **Executors** (this skill) execute
3. **Validator** (this skill) **calls** `skills/vdl-vll.md` via `interface.py`
4. **Feedback** (this skill) manages re-execution

## Interface

The Validator Agent uses `ValidationInterface` to consume the external skill:

```python
from src.agents.validator.interface import ValidationInterface

interface = ValidationInterface()
score, explanation, passed = interface.fuse(vdl_result, vll_result)
```

## Files
- `src/agents/validator/interface.py` - Adapter for external skill
- `skills/vdl-vll.md` - Actual implementation (weights, methodology, etc)
```
