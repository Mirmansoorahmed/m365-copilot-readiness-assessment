"""Synthetic sensitive-information-type (SIT) hints.

Used on the synthetic fixtures only (``Item.text_sample``). Live content is
not read by default. Two German patterns, each with its real checksum so a
random digit string is not reported:

* IBAN (DE): ISO 13616 mod-97 check.
* Steuer-ID (11 digits): ISO 7064 MOD 11,10 check digit.
"""
from __future__ import annotations

import re

IBAN_RE = re.compile(r"\bDE\d{2}(?:\s?\d{4}){4}\s?\d{2}\b")
TAXID_RE = re.compile(r"(?<!\d)[1-9]\d{10}(?!\d)")


def iban_valid(iban: str) -> bool:
    s = iban.replace(" ", "").upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", s):
        return False
    rearranged = s[4:] + s[:4]
    digits = "".join(str(int(c, 36)) for c in rearranged)
    return int(digits) % 97 == 1


def make_iban(bank_and_account: str) -> str:
    """Build a checksum-valid DE IBAN from an 18-digit BBAN (fixtures only)."""
    assert len(bank_and_account) == 18 and bank_and_account.isdigit()
    check = 98 - int(bank_and_account + "131400") % 97   # 'DE' -> 13 14, then '00'
    return f"DE{check:02d}{bank_and_account}"


def taxid_check_digit(first10: str) -> int:
    product = 10
    for ch in first10:
        total = (int(ch) + product) % 10
        if total == 0:
            total = 10
        product = (total * 2) % 11
    check = 11 - product
    return 0 if check == 10 else check


def taxid_valid(value: str) -> bool:
    return (len(value) == 11 and value.isdigit() and value[0] != "0"
            and taxid_check_digit(value[:10]) == int(value[10]))


def sit_hints(text: str | None) -> tuple[str, ...]:
    """Return evidence strings for each valid SIT hit (values masked)."""
    if not text:
        return ()
    hints = []
    for m in IBAN_RE.finditer(text):
        raw = m.group(0).replace(" ", "")
        if iban_valid(raw):
            hints.append(f"IBAN (DE) checksum-valid: {raw[:4]}…{raw[-2:]}")
    for m in TAXID_RE.finditer(text):
        if taxid_valid(m.group(0)):
            hints.append(f"Steuer-ID checksum-valid: {m.group(0)[:2]}…{m.group(0)[-1]}")
    return tuple(hints)
