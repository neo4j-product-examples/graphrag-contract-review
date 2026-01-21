import os
import json

def process_pdf(pdf_path: str) -> str:
    """
    MOCK MODE:
    Return extracted contract JSON from ./data/mock_json/<PDF_BASENAME>.json
    If it doesn't exist, return a generic mock JSON.
    """
    base = os.path.splitext(os.path.basename(pdf_path))[0]
    mock_path = os.path.join("./data/mock_json", f"{base}.json")

    if os.path.exists(mock_path):
        with open(mock_path, "r", encoding="utf-8") as f:
            return f.read()

    mock = {
        "source_pdf": os.path.basename(pdf_path),
        "contract_type": "Service Agreement",
        "parties": [{"name": "Party A"}, {"name": "Party B"}],
        "effective_date": "2024-01-01",
        "term": {"type": "fixed", "months": 12},
        "clauses": [
            {"type": "termination", "notice_days": 30, "text": "Either party may terminate with 30 days notice."},
            {"type": "liability", "cap_amount": None, "text": "Liability cap not specified."},
            {"type": "auto_renewal", "enabled": True, "text": "Renews automatically unless cancelled."}
        ],
        "extracted_risk_flags": ["missing_liability_cap", "auto_renewal"]
    }
    return json.dumps(mock, indent=2)


def main():
    input_dir = "./data/input"
    pdfs = [f for f in os.listdir(input_dir) if f.lower().endswith(".pdf")]

    for pdf in pdfs:
        pdf_path = os.path.join(input_dir, pdf)
        print(f"Processing {pdf}...")
        extracted = process_pdf(pdf_path)

        out_base = os.path.splitext(pdf)[0]
        out_path = os.path.join("./data/output", f"{out_base}.json")
        os.makedirs("./data/output", exist_ok=True)

        with open(out_path, "w", encoding="utf-8") as f:
            f.write(extracted)

        print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()

