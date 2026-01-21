from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, Any, List
import yaml


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


def _compile(pattern: str):
    return re.compile(pattern, re.IGNORECASE | re.DOTALL)


def score_contract(extracted: Dict[str, Any], rules: Dict[str, Any]) -> Dict[str, Any]:
    clauses = extracted.get("clauses", [])
    category_weights = rules["categories"]
    severity_weights = rules["severity_weights"]
    rule_defs = rules["rules"]

    category_scores = {k: 0 for k in category_weights}
    category_hits = {k: 0 for k in category_weights}
    findings = []

    for rule in rule_defs:
        matches = []

        for clause in clauses:
            text = _normalize(clause.get("text", ""))

            any_match = any(
                _compile(p["regex"]).search(text)
                for p in rule.get("match", {}).get("any", [])
            )

            not_match = any(
                _compile(p["regex"]).search(text)
                for p in rule.get("match", {}).get("not_any", [])
            )

            if any_match and not not_match:
                matches.append({
                    "clause_id": clause.get("id", ""),
                    "text_snippet": text[:200]
                })

        if matches:
            weight = category_weights[rule["category"]]["weight"]
            severity = severity_weights[rule["severity"]]
            score = int(rule["points"] * weight * severity)

            category_scores[rule["category"]] += score
            category_hits[rule["category"]] += 1

            findings.append({
                "rule_id": rule["id"],
                "category": rule["category"],
                "severity": rule["severity"],
                "points": score,
                "description": rule["description"],
                "remediation": rule["remediation"],
                "evidence": matches
            })

    total_score = sum(category_scores.values())

    def level(score):
        if score >= 70:
            return "CRITICAL"
        if score >= 40:
            return "HIGH"
        if score >= 20:
            return "MEDIUM"
        return "LOW"

    return {
        "risk_summary": {
            "overall_score": total_score,
            "overall_level": level(total_score),
            "category_scores": {
                k: {
                    "score": v,
                    "level": level(v),
                    "hits": category_hits[k]
                }
                for k, v in category_scores.items()
            }
        },
        "findings": findings
    }


def main(input_json: str):
    with open("risk_playbook/risk_rules.yaml") as f:
        rules = yaml.safe_load(f)

    with open(input_json) as f:
        extracted = json.load(f)

    scored = score_contract(extracted, rules)

    out_path = Path(input_json).with_suffix(".risk.json")
    with open(out_path, "w") as f:
        json.dump(scored, f, indent=2)

    print(f"Risk analysis written to: {out_path}")


if __name__ == "__main__":
    import sys
    main(sys.argv[1])
