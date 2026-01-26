# run_portfolio.py
import os
import re
import json
import glob
import argparse
import subprocess
from datetime import datetime
from collections import defaultdict

from neo4j import GraphDatabase

SEVERITY_RANK = {"Unknown": 0, "Low": 1, "Medium": 2, "High": 3, "Critical": 4}


def stem(path: str) -> str:
    base = os.path.basename(path)
    return re.sub(r"\.[^.]+$", "", base)


def run_script(script_name: str) -> None:
    cmd = ["python3", script_name]
    print("RUN:", " ".join(cmd))
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        if r.stdout.strip():
            print(r.stdout)
        if r.stderr.strip():
            print(r.stderr)
        raise RuntimeError(f"Failed: {script_name}")
    if r.stdout.strip():
        print(r.stdout)


def connect_neo4j():
    uri = os.environ.get("NEO4J_URI")
    user = os.environ.get("NEO4J_USER")
    pwd = os.environ.get("NEO4J_PASSWORD")
    if not (uri and user and pwd):
        raise RuntimeError("Missing NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD in environment")
    return GraphDatabase.driver(uri, auth=(user, pwd))


def severity_ok(sev: str, min_sev: str | None) -> bool:
    sev = sev if sev in SEVERITY_RANK else "Unknown"
    if not min_sev:
        return True
    return SEVERITY_RANK[sev] >= SEVERITY_RANK.get(min_sev, 0)


def query_findings(driver, contract_ids: list[str]) -> list[dict]:
    """
    Generic query to work across slightly different schemas.
    It will:
      - find Contract nodes by contract_id/doc_id/name
      - traverse to Clause nodes
      - optionally join Risk nodes
      - return clause text as evidence if Risk evidence isn't available
    """
    cypher = """
    MATCH (c:Contract)
    WHERE c.contract_id IN $contract_ids OR c.doc_id IN $contract_ids OR c.name IN $contract_ids
    OPTIONAL MATCH (c)-[:HAS_CLAUSE|CONTAINS|HAS_SECTION*1..2]->(cl:Clause)
    OPTIONAL MATCH (cl)-[:HAS_RISK|RISK|MENTIONS_RISK]->(r:Risk)
    WITH c, cl, r
    WHERE cl IS NOT NULL
    RETURN
      coalesce(c.contract_id, c.doc_id, c.name) AS contract_id,
      coalesce(cl.clause_id, cl.id, cl.uuid, toString(id(cl))) AS clause_id,
      coalesce(cl.type, cl.clause_type, cl.category, "Unknown") AS clause_type,
      coalesce(r.risk_type, r.type, r.category, cl.risk_type, "Unclassified") AS risk_type,
      coalesce(r.severity, cl.severity, "Unknown") AS severity,
      coalesce(r.score, cl.risk_score, cl.score, 0.0) AS risk_score,
      coalesce(r.evidence, cl.text, cl.content, "") AS evidence_text,
      coalesce(r.page, cl.page, cl.page_num, null) AS page
    """

    with driver.session() as session:
        rows = session.run(cypher, contract_ids=contract_ids).data()

    findings = []
    for x in rows:
        evidence = (x.get("evidence_text") or "").strip()
        if not evidence:
            continue
        sev = x.get("severity") or "Unknown"
        if sev not in SEVERITY_RANK:
            sev = "Unknown"
        findings.append(
            {
                "contract_id": x.get("contract_id"),
                "clause_id": x.get("clause_id"),
                "clause_type": x.get("clause_type"),
                "risk_type": x.get("risk_type"),
                "severity": sev,
                "risk_score": float(x.get("risk_score") or 0.0),
                "evidence_text": evidence[:800],
                "page": x.get("page"),
            }
        )
    return findings


def dedupe(findings: list[dict]) -> list[dict]:
    seen = set()
    out = []
    for f in findings:
        k = (f.get("contract_id"), f.get("clause_id"), f.get("risk_type"), f.get("severity"))
        if k in seen:
            continue
        seen.add(k)
        out.append(f)
    return out


def aggregate(findings: list[dict], min_severity: str | None, input_contract_ids: list[str]) -> dict:
    filtered = [f for f in findings if severity_ok(f.get("severity", "Unknown"), min_severity)]
    ranked = sorted(
        filtered,
        key=lambda f: (SEVERITY_RANK.get(f.get("severity", "Unknown"), 0), f.get("risk_score", 0.0)),
        reverse=True,
    )

    severity_counts = defaultdict(int)
    risk_type_counts = defaultdict(int)

    per_contract = defaultdict(
        lambda: {
            "contract_id": None,
            "risk_score_total": 0.0,
            "max_severity": "Unknown",
            "finding_count": 0,
            "top_risk_types": defaultdict(int),
            "top_findings": [],
        }
    )

    # Ensure all contracts appear in rollup even if zero findings/clauses
    for cid in input_contract_ids:
        per_contract[cid]["contract_id"] = cid

    for f in filtered:
        cid = f["contract_id"]
        pc = per_contract[cid]
        pc["risk_score_total"] += float(f.get("risk_score", 0.0))
        pc["finding_count"] += 1

        if SEVERITY_RANK.get(f["severity"], 0) > SEVERITY_RANK.get(pc["max_severity"], 0):
            pc["max_severity"] = f["severity"]

        pc["top_risk_types"][f["risk_type"]] += 1
        severity_counts[f["severity"]] += 1
        risk_type_counts[f["risk_type"]] += 1

    contracts = []
    for cid, pc in per_contract.items():
        top_types = sorted(pc["top_risk_types"].items(), key=lambda t: t[1], reverse=True)[:5]
        pc["top_risk_types"] = [{"risk_type": k, "count": v} for k, v in top_types]
        contracts.append(pc)

    # Rank contracts by max severity then total risk score
    contracts = sorted(
        contracts,
        key=lambda c: (SEVERITY_RANK.get(c["max_severity"], 0), c["risk_score_total"]),
        reverse=True,
    )

    # Attach top findings per contract
    by_contract = defaultdict(list)
    for f in ranked:
        by_contract[f["contract_id"]].append(f)
    for c in contracts:
        c["top_findings"] = by_contract[c["contract_id"]][:5]

    top_risk_types = sorted(risk_type_counts.items(), key=lambda t: t[1], reverse=True)[:10]
    top_contracts = [
        {
            "contract_id": c["contract_id"],
            "risk_score_total": round(c["risk_score_total"], 4),
            "max_severity": c["max_severity"],
            "finding_count": c["finding_count"],
        }
        for c in contracts[:10]
    ]

    return {
        "portfolio_summary": {
            "total_contracts": len(input_contract_ids),
            "total_findings": len(filtered),
            "severity_counts": dict(severity_counts),
            "top_risk_types": [{"risk_type": k, "count": v} for k, v in top_risk_types],
            "top_contracts": top_contracts,
        },
        "contracts": contracts,
        "findings": ranked[:50],
    }


def validate(report: dict) -> list[str]:
    msgs = []
    for f in report.get("findings", []):
        if not f.get("contract_id") or not f.get("clause_id"):
            msgs.append("ERROR: finding missing contract_id or clause_id")
            break
        if not (f.get("evidence_text") or "").strip():
            msgs.append("ERROR: finding missing evidence_text")
            break
    return msgs


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--pdf_glob", default="data/**/*.pdf")
    p.add_argument("--min_severity", default="High", choices=["Low", "Medium", "High", "Critical"])
    p.add_argument("--out", default="outputs/portfolio_risk_report.json")
    p.add_argument("--skip_ingest", action="store_true")
    args = p.parse_args()

    pdfs = sorted(glob.glob(args.pdf_glob, recursive=True))
    if not pdfs:
        raise RuntimeError(f"No PDFs matched: {args.pdf_glob}")
    contract_ids = [stem(x) for x in pdfs]

    if not args.skip_ingest:
        run_script("convert-pdf-to-json.py")
        run_script("create_graph_from_json.py")

    driver = connect_neo4j()
    try:
        findings = query_findings(driver, contract_ids)
    finally:
        driver.close()

    findings = dedupe(findings)
    report = aggregate(findings, args.min_severity, contract_ids)

    out_obj = {
        "metadata": {
            "run_at": datetime.utcnow().isoformat() + "Z",
            "min_severity": args.min_severity,
            "input_contract_ids": contract_ids,
            "pdf_count": len(pdfs),
        },
        **report,
    }

    out_obj["validation"] = validate(out_obj)

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out_obj, f, indent=2, ensure_ascii=False)

    print("WROTE:", args.out)
    for m in out_obj["validation"]:
        print(m)


if __name__ == "__main__":
    main()

