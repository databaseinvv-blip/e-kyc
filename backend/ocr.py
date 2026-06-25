"""
ocr.py — Extracts text data from NRIC (MyKad) and Passport documents.

- NRIC: uses EasyOCR + regex to find the 12-digit IC number and name.
- Passport: uses MRZ (Machine Readable Zone) parsing, falls back to OCR.
"""
import re
import cv2
import numpy as np

# EasyOCR reader is heavy to init, so load it once (lazy).
_reader = None


def _get_reader():
    global _reader
    if _reader is None:
        import easyocr
        _reader = easyocr.Reader(["en", "ms"], gpu=False)
    return _reader


# Malaysian IC format: YYMMDD-PB-###G (12 digits, sometimes with dashes)
IC_REGEX = re.compile(r"\b(\d{6}[-\s]?\d{2}[-\s]?\d{4})\b")


def _clean_ic(raw: str) -> str:
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 12:
        return f"{digits[0:6]}-{digits[6:8]}-{digits[8:12]}"
    return raw


def extract_nric(image_path: str) -> dict:
    """Extract IC number and name candidates from a MyKad image."""
    reader = _get_reader()
    results = reader.readtext(image_path, detail=0)
    full_text = "\n".join(results)

    ic_number = None
    m = IC_REGEX.search(full_text)
    if m:
        ic_number = _clean_ic(m.group(1))

    # Name heuristic: the longest all-caps alphabetic line that isn't a keyword.
    name = None
    blacklist = {"MYKAD", "KAD PENGENALAN", "MALAYSIA", "WARGANEGARA",
                 "LELAKI", "PEREMPUAN", "ISLAM"}
    candidates = []
    for line in results:
        clean = line.strip()
        upper = clean.upper()
        if (clean.isupper() and clean.replace(" ", "").isalpha()
                and upper not in blacklist and len(clean) > 4):
            candidates.append(clean)
    if candidates:
        name = max(candidates, key=len)

    return {
        "document_type": "NRIC",
        "ic_number": ic_number,
        "name": name,
        "raw_text": full_text,
    }


def extract_passport(image_path: str) -> dict:
    """Extract passport fields via MRZ parsing, with OCR fallback."""
    data = {"document_type": "PASSPORT", "passport_number": None,
            "name": None, "nationality": None, "raw_text": ""}
    try:
        from fastmrz import FastMRZ
        mrz = FastMRZ()
        parsed = mrz.get_details(image_path)
        if parsed and parsed.get("status") == "SUCCESS":
            data["passport_number"] = parsed.get("document_number")
            given = parsed.get("given_name", "")
            surname = parsed.get("surname", "")
            data["name"] = f"{given} {surname}".strip()
            data["nationality"] = parsed.get("nationality")
            data["raw_text"] = str(parsed)
            return data
    except Exception as e:
        data["raw_text"] = f"MRZ failed: {e}"

    # Fallback: plain OCR
    reader = _get_reader()
    results = reader.readtext(image_path, detail=0)
    data["raw_text"] = "\n".join(results)
    return data


def extract_document(image_path: str, doc_type: str) -> dict:
    """Router: dispatch to NRIC or Passport extractor."""
    if doc_type.upper() == "PASSPORT":
        return extract_passport(image_path)
    return extract_nric(image_path)
