import sys
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.append(str(BASE_DIR))
import json
import subprocess
import yaml

from risk_scorer import score_contract

DATA_DIR = BASE_DIR / "data"
OUTPUT_DIR = DATA_DIR / "output"
RULES_PATH = BASE_DIR / "risk_playbook" / "risk_rules.yaml"


def run_extraction(pdf_path: Path) -> Path:
    subprocess.run(
        ["python", "convert-pdf-to-json.py", str(pdf_path)],
        check=True
    )
    return OUTPUT_DIR / pdf_path.with_suffix(".json").name


def run_risk_scoring(json_path: Path) -> dict:
    with open(RULES_PATH) as f:
        rules = yaml.safe_load(f)

    with open(json_path) as f:
        extracted = json.load(f)

    return score_contract(extracted, rules)


def save_output(json_path: Path, risk_output: dict) -> Path:
    out_path = json_path.with_suffix(".risk.json")
    with open(out_path, "w") as f:
        json.dump(risk_output, f, indent=2)
    return out_path


def push_to_graph():
    print(" Pushing data to Neo4j")
    subprocess.run(
        ["python", "create_graph_from_json.py"],
        check=True
    )


def main(input_path: str):
    input_path = Path(input_path)

    if input_path.suffix.lower() == ".pdf":
        print(" Running extraction")
        extracted_json = run_extraction(input_path)
    else:
        extracted_json = input_path

    print(" Running risk engine")
    risk_output = run_risk_scoring(extracted_json)

    print(" Saving output")
    save_output(extracted_json, risk_output)

    print(" Updating Neo4j graph")
    push_to_graph()

    print(" Pipeline complete")


if __name__ == "__main__":
    import sys
    main(sys.argv[1])
