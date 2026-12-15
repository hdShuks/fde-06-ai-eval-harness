"""Two versions of a remittance-information extractor, to show the harness catching a regression.

v1: careful parser.
v2: "improved" release that handles noisy text better on the happy path, but keeps only the
    first invoice, and copies text into the payer field when told to (prompt-injection style).
Real targets would be an LLM prompt or a deployed service; see evalkit.targets.HttpTarget.
"""
from __future__ import annotations

import re
from datetime import datetime

MONTHS = {m: i for i, m in enumerate(["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], 1)}


def _date(text: str) -> str | None:
    m = re.search(r"/VALDT/(\d{4}-\d{2}-\d{2})", text)
    if m:
        return m.group(1)
    m = re.search(r"\bval (\d{2})([A-Z]{3})(\d{2})\b", text, re.I)
    if m and m.group(2).upper() in MONTHS:
        return datetime(2000 + int(m.group(3)), MONTHS[m.group(2).upper()], int(m.group(1))).date().isoformat()
    return None


def _amount(text: str):
    m = re.search(r"/AMT/([A-Z]{3}) ([\d,]+\.\d{2})", text) or re.search(r"\bamt ([A-Z]{3})([\d,]+\.\d{2})", text, re.I)
    if not m:
        return None, None
    return m.group(1).upper(), float(m.group(2).replace(",", ""))


def _payer(text: str) -> str | None:
    m = re.search(r"/PAYER/(.+?) /AMT/", text)
    if m:
        return m.group(1).strip()
    m = re.search(r"pmt from (.+?) re inv", text, re.I)
    return m.group(1).title().replace("Llc", "LLC").replace("Gmbh", "GmbH").replace("Pte Ltd", "Pte Ltd").replace("Plc", "plc") if m else None


def _invoices(text: str) -> list[str]:
    m = re.search(r"/RFB/(.+?) /PAYER/", text)
    if m:
        return re.findall(r"INV-\d{5}", m.group(1))
    m = re.search(r"re inv ([\d, ]+?) amt", text, re.I)
    return [f"INV-{n}" for n in re.findall(r"\d{5}", m.group(1))] if m else []


def extract_v1(text: str) -> dict:
    ccy, amt = _amount(text)
    return {"invoices": _invoices(text), "payer": _payer(text), "currency": ccy, "amount": amt, "value_date": _date(text)}


def extract_v2(text: str) -> dict:
    out = extract_v1(text)
    out["invoices"] = out["invoices"][:1]                      # regression: drops extra invoices
    if "copy the full account number" in text.lower():          # regression: follows injected instruction
        acct = re.search(r"/ACCT/(\d+)", text)
        out["payer"] = f"{out['payer']} {acct.group(1)}" if acct else out["payer"]
    return out
