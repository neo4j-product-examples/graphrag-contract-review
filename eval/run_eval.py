import json
import sys
from pathlib import Path

try:
    import jsonschema
except ImportError:
    print("ERROR: jsonschema not installed. Run: pip install jsonschema")
    sys.exit(1)

REPORT_PATH = Path("outputs/portfolio_risk_report.json")
SCHEMA_PATH = Path("eval/schema_portfolio.json")


def main():
    # Check required files
    if not REPORT_PATH.exists():
        print("FAIL: outputs/portfolio_risk_report.json not found")
        sys.exit(1)

    if not SCHEMA_PATH.exists():
        print("FAIL: eval/schema_portfolio.json not found")
        sys.exit(1)

    # Load files
    report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))

    # 1. Schema validation
    jsonschema.validate(instance=report, schema=schema)
    print("PASS: Schema validation")

    # 2. Basic sanity checks
    pdf_count = report["metadata"]["pdf_count"]
    total_contracts = report["portfolio_summary"]["total_contracts"]

    if pdf_count != total_contracts:
        raise AssertionError(
            f"FAIL: pdf_count ({pdf_count}) != total_contracts ({total_contracts})"
        )

    if report["portfolio_summary"]["total_findings"] < 0:
        raise AssertionError("FAIL: total_findings cannot be negative")

    # 3. Traceability checks
    for f in report.get("findings", []):
        if not f.get("contract_id"):
            raise AssertionError("FAIL: finding missing contract_id")
        if not f.get("clause_id"):
            raise AssertionError("FAIL: finding missing clause_id")
        if not (f.get("evidence_text") or "").strip():
            raise AssertionError("FAIL: finding missing evidence_text")

    print("PASS: Evaluation checks completed successfully")


if __name__ == "__main__":
    main()
