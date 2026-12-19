"""Paper attendance register -> attendance events, with a teacher check in between.

Pipeline
  1. OCR the photo. Engine: Windows' built-in OCR (no download, runs offline); RapidOCR if installed.
  2. Rebuild table rows from word boxes (cluster words by vertical position, then read left to right).
  3. Match each row to an enrolled person: fuzzy match on roll number with OCR-confusion repair
     (O->0, I/l->1, S->5, B->8 inside the digit part), falling back to the name.
  4. Read the mark on the row: P / present / tick -> present, A / AB / absent / X -> absent. If OCR missed it,
     measure the ink in the mark cell: ink -> "unclear" (teacher decides), empty -> "blank". Never guesses present.
  5. Return a preview. Nothing is saved until the teacher confirms; the photo is deleted immediately.

Confirmed rows become AttendanceEvent(source="ocr", raw_confidence=match score), so a weak match raises the
"low identity confidence" signal and the T1 "marked far above evidence" rule still applies to registers.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from difflib import SequenceMatcher
from pathlib import Path
import io
import httpx
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


SOURCE = "ocr"
PS_SCRIPT = Path(__file__).with_name("winocr.ps1")
INK_SCRIPT = Path(__file__).with_name("inkcheck.ps1")
PRESENT = {"P", "PR", "PRESENT", "PRES", "✓", "✔", "V", "/", "Y", "YES", "1"}
ABSENT = {"A", "AB", "ABS", "ABSENT", "X", "×", "N", "NO", "0"}
DIGIT_FIX = str.maketrans({"O": "0", "o": "0", "D": "0", "Q": "0", "I": "1", "l": "1", "|": "1", "i": "1",
                           "S": "5", "s": "5", "B": "8", "Z": "2", "z": "2", "G": "6", "T": "7"})

def _shrink_for_ocr_space(image: bytes, max_bytes: int = 950_000) -> tuple[bytes, str]:
    """Keep images under OCR.space's 1 MB free-tier limit using Pillow."""
    if len(image) <= max_bytes:
        return image, "image/jpeg"
    from PIL import Image

    img = Image.open(io.BytesIO(image)).convert("RGB")
    img.thumbnail((2000, 2000))
    for quality in (80, 68, 55):
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=quality, optimize=True)
        data = buf.getvalue()
        if len(data) <= max_bytes:
            return data, "image/jpeg"
    return data, "image/jpeg"


def _ocr_space_words(image: bytes, suffix: str = ".jpg") -> dict:
    """Call OCR.space API and return the exact {width, height, words} format."""
    api_key = os.getenv("OCR_SPACE_API_KEY")
    engine = os.getenv("OCR_SPACE_ENGINE", "2")
    payload, mime = _shrink_for_ocr_space(image)
    ext = ".jpg" if mime == "image/jpeg" and len(image) > 950_000 else suffix

    resp = httpx.post(
        "https://api.ocr.space/parse/image",
        headers={"apikey": api_key},
        files={"file": (f"register{ext}", payload, mime)},
        data={
            "OCREngine": engine,
            "isOverlayRequired": "true",
            "language": "auto",
        },
        timeout=45.0,
    )
    resp.raise_for_status()
    raw = (resp.text or "").strip()
    if not raw:
        raise RuntimeError("OCR.space returned an empty response.")
    try:
        data = json.loads(raw, strict=False)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"OCR.space returned invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise RuntimeError("OCR.space returned unexpected JSON.")
    if data.get("IsErroredOnProcessing"):
        raise RuntimeError(str(data.get("ErrorMessage") or "OCR.space error"))

    words: list[dict] = []
    parsed_results = data.get("ParsedResults") or []
    if parsed_results:
        lines = (parsed_results[0].get("TextOverlay") or {}).get("Lines") or []
        for line in lines:
            for w in line.get("Words") or []:
                words.append({
                    "t": w.get("WordText", ""),
                    "x": int(w.get("Left", 0)),
                    "y": int(w.get("Top", 0)),
                    "w": int(w.get("Width", 0)),
                    "h": int(w.get("Height", 0)),
                })
    return {"width": 0, "height": 0, "words": words}
def _local_engine_name() -> str | None:
    if os.name == "nt" and PS_SCRIPT.exists():
        return "windows"
    try:
        import rapidocr_onnxruntime  # noqa: F401
        return "rapidocr"
    except ImportError:
        return None


def engine_name() -> str | None:
    if os.getenv("OCR_SPACE_API_KEY"):
        return "ocr_space"
    return _local_engine_name()


AVAILABLE = engine_name() is not None

def _pdf_to_jpegs(pdf_bytes: bytes, max_pages: int = 3, dpi: int = 180) -> list[bytes]:
    """Render PDF pages to JPEG bytes so both OCR.space (<1 MB) and Windows OCR can read them."""
    import pymupdf as fitz

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    pages: list[bytes] = []
    try:
        for i in range(min(len(doc), max_pages)):
            pix = doc[i].get_pixmap(dpi=dpi, colorspace=fitz.csRGB, alpha=False)
            pages.append(pix.tobytes("jpeg"))
    finally:
        doc.close()
    return pages


def ocr_words(image: bytes, suffix: str = ".jpg") -> dict:
    if suffix.lower() == ".pdf" or image[:4] == b"%PDF":
        all_words: list[dict] = []
        y_offset = 0
        for page_jpg in _pdf_to_jpegs(image):
            res = ocr_words(page_jpg, ".jpg")
            page_h = res.get("height") or 0
            for w in res.get("words") or []:
                all_words.append({**w, "y": w["y"] + y_offset})
            max_y = max((w["y"] + w["h"] for w in (res.get("words") or [])), default=0)
            y_offset += max(page_h, max_y) + 100
        return {"width": 0, "height": y_offset, "words": all_words}

    """Return {"width", "height", "words": [{"t", "x", "y", "w", "h"}]}."""
    if os.getenv("OCR_SPACE_API_KEY"):
        try:
            return _ocr_space_words(image, suffix)
        except Exception as exc:
            print(f"[ocr_register] OCR.space failed, falling back to local OCR: {exc}")

    eng = _local_engine_name()
    if eng is None:
        raise RuntimeError("No OCR engine available on this machine.")

    fd, path = tempfile.mkstemp(suffix=suffix)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(image)
        if eng == "windows":
            out = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PS_SCRIPT), path],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90,
            )
            if out.returncode != 0:
                detail = (out.stderr or out.stdout or "no output").strip()
                raise RuntimeError("Windows OCR failed: " + detail[-400:])
            raw = (out.stdout or "").strip()
            if not raw:
                raise RuntimeError("Windows OCR returned empty output.")
            try:
                data = json.loads(raw, strict=False)
            except json.JSONDecodeError as exc:
                raise RuntimeError(f"Windows OCR returned invalid JSON: {exc}") from exc
            if not isinstance(data, dict):
                raise RuntimeError("Windows OCR returned unexpected output.")
            if isinstance(data.get("words"), dict):
                data["words"] = [data["words"]]
            return data
        from rapidocr_onnxruntime import RapidOCR
        res, _ = RapidOCR()(path)
        words = []
        for box, text, _conf in res or []:
            xs, ys = [p[0] for p in box], [p[1] for p in box]
            for k, tok in enumerate(text.split()):
                words.append({"t": tok, "x": int(min(xs)) + k, "y": int(min(ys)), "w": int(max(xs) - min(xs)), "h": int(max(ys) - min(ys))})
        return {"width": 0, "height": 0, "words": words}
    finally:
        try:
            os.remove(path)  # privacy default: the register photo is never kept
        except OSError:
            pass


def rows_from_words(words: list[dict]) -> list[list[dict]]:
    """Cluster words into table rows by vertical centre."""
    if not words:
        return []
    hs = sorted(w["h"] for w in words if w["h"] > 0) or [20]
    tol = max(6, hs[len(hs) // 2] * 0.6)
    rows: list[list[dict]] = []
    for w in sorted(words, key=lambda w: w["y"] + w["h"] / 2):
        cy = w["y"] + w["h"] / 2
        if rows and abs(cy - rows[-1][0]["_cy"]) <= tol:
            w["_cy"] = rows[-1][0]["_cy"]
            rows[-1].append(w)
        else:
            w["_cy"] = cy
            rows.append([w])
    return [sorted(r, key=lambda w: w["x"]) for r in rows]


def _norm_roll(tok: str) -> str:
    tok = re.sub(r"[^0-9A-Za-z|]", "", tok)
    m = re.match(r"^(\w{4})([A-Za-z]{2,5})(\w+)$", tok)  # e.g. 2024 CSA 006: fix digits only in numeric parts
    if m:
        return (m.group(1).translate(DIGIT_FIX) + m.group(2).upper() + m.group(3).translate(DIGIT_FIX)).upper()
    return tok.upper()


def _sim(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def _read_mark(t: str) -> str | None:
    u = re.sub(r"[^A-Za-z✓✔×/|10]", "", t).upper()
    return "present" if u in PRESENT else "absent" if u in ABSENT else None


def _ink(image: bytes, suffix: str, rects: list[tuple]) -> list[float]:
    """Share of dark pixels in each rectangle (Windows: System.Drawing; elsewhere unavailable -> zeros)."""
    if not rects or os.name != "nt":
        return [0.0] * len(rects)
    fd, path = tempfile.mkstemp(suffix=suffix)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(image)
        spec = ";".join(",".join(str(int(v)) for v in r) for r in rects)
        out = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(INK_SCRIPT), path, spec],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        vals = json.loads((out.stdout or "").strip() or "[]", strict=False)
        return [float(v) for v in (vals if isinstance(vals, list) else [vals])]
    except Exception:
        return [0.0] * len(rects)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def _second_pass(image: bytes, suffix: str, rows: list[dict]) -> None:
    """Rows whose mark OCR missed: look at the ink in the mark cell (column located from the marks that were read).
    Ink but unreadable -> "unclear" for the teacher; empty cell -> "blank". Never guesses "present"."""
    xs = sorted(r["_mark_x"] for r in rows if r.get("_mark_x") is not None)
    todo = [r for r in rows if r["status"] == "unclear"]
    if xs and todo:
        mx = xs[len(xs) // 2]
        rects = [(mx - 25, r["_cy"] - r["_h"] * 0.9, 90, r["_h"] * 1.8) for r in todo]
        for r, ink in zip(todo, _ink(image, suffix, rects)):
            r["ink"] = round(ink, 3)
            if ink < 0.004:
                r["status"] = "blank"
            else:
                r["note"] = "There is a mark here but it could not be read. Please check."
    for r in rows:
        for k in ("_mark_x", "_cy", "_h"):
            r.pop(k, None)


def parse(image: bytes, roster: list[dict], suffix: str = ".jpg") -> dict:
    """roster: [{"person_id", "external_id", "name"}] of people enrolled in the session."""
    data = ocr_words(image, suffix)
    rows = rows_from_words(data.get("words") or [])
    by_roll = {r["external_id"].upper(): r for r in roster}
    out, seen, unmatched = [], set(), []
    for row in rows:
        toks = [w["t"] for w in row]
        text = " ".join(toks)
        best, score, roll_idx = None, 0.0, -1
        # 1) roll number: single token, or two adjacent tokens OCR split apart
        cands = [(i, toks[i]) for i in range(len(toks))] + [(i, toks[i] + toks[i + 1]) for i in range(len(toks) - 1)]
        for i, tok in cands:
            n = _norm_roll(tok)
            if len(n) < 5:
                continue
            for roll, person in by_roll.items():
                s = _sim(n, roll)
                if s > score:
                    best, score, roll_idx = person, s, i
        method = "roll"
        if score < 0.8:
            # 2) name fallback
            joined = re.sub(r"[^a-z ]", "", text.lower())
            nbest, nscore = None, 0.0
            for person in roster:
                nm = person["name"].lower()
                s = max((_sim(nm, joined[i:i + len(nm)]) for i in range(0, max(1, len(joined) - len(nm) + 1), 2)), default=0)
                if s > nscore:
                    nbest, nscore = person, s
            if nscore >= 0.82:
                best, score, method, roll_idx = nbest, nscore * 0.9, "name", -1
            else:
                if re.search(r"\d{3,}", text):
                    unmatched.append(text)
                continue
        # 3) mark: look at tokens after the roll number, last one wins (mark column is on the right)
        status, mark_x = "unclear", None
        tail = row[roll_idx + 1:] if roll_idx >= 0 else row
        for w in reversed(tail):
            m = _read_mark(w["t"])
            if m:
                status, mark_x = m, w["x"]
                break
        dup = best["person_id"] in seen
        seen.add(best["person_id"])
        out.append({"person_id": best["person_id"], "external_id": best["external_id"], "name": best["name"],
                    "status": status, "match_score": round(score, 3), "matched_by": method, "line": text,
                    "duplicate": dup, "_mark_x": mark_x, "_cy": row[0]["_cy"], "_h": max(w["h"] for w in row)})
    _second_pass(image, suffix, out)
    missing = [r for r in roster if r["person_id"] not in seen]
    return {"engine": engine_name(), "rows": out, "unmatched_lines": unmatched[:30],
            "missing": [{"person_id": r["person_id"], "external_id": r["external_id"], "name": r["name"]} for r in missing],
            "summary": {"read": len(out), "present": sum(r["status"] == "present" for r in out),
                        "absent": sum(r["status"] == "absent" for r in out),
                        "unclear": sum(r["status"] == "unclear" for r in out), "blank": sum(r["status"] == "blank" for r in out),
                        "not_found": len(missing)}}
