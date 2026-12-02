"""
Guardrails editoriais: carrega regras do config/guardrails.yml e aplica
curadoria ao texto final gerado pelo modelo de IA.
"""
import re
import yaml
from pathlib import Path

_CONFIG_PATH = Path(__file__).parent.parent / "config" / "guardrails.yml"


def _load_rules():
    with open(_CONFIG_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f).get("rules", [])


def aplicar_guardrails(texto: str) -> str:
    """Aplica todas as regras do guardrails.yml ao texto gerado."""
    if not texto:
        return texto

    for rule in _load_rules():
        if rule.get("type") == "forbidden_terms":
            replacement = rule.get("replacement", "[valor absoluto]")
            for term in rule.get("terms", []):
                pattern = re.compile(rf"\b{re.escape(term)}\b", re.IGNORECASE)
                text_before = texto
                texto = pattern.sub(replacement, texto)
                if texto != text_before:
                    print(f"[GUARDRAIL] Regra '{rule['id']}': substituído '{term}' → '{replacement}'")

    return texto
