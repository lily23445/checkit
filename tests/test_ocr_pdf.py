"""Register PDFs: every page is rendered and OCR'd, and page 2's words sit below page 1's."""
import pymupdf

from backend.adapters import ocr_register as o


def _pdf(lines):
    doc = pymupdf.open()
    for text in lines:
        doc.new_page().insert_text((72, 100), text, fontsize=18)
    return doc.tobytes()


def test_pdf_pages_render_to_jpeg():
    pages = o._pdf_to_jpegs(_pdf(["one", "two", "three", "four"]))
    assert len(pages) == 3  # capped at max_pages
    assert all(p[:2] == b"\xff\xd8" for p in pages)  # JPEG


def test_pdf_words_are_stacked_by_page(monkeypatch):
    calls = []

    def fake(image, suffix=".jpg"):
        if suffix == ".pdf" or image[:4] == b"%PDF":
            return real(image, suffix)
        calls.append(suffix)
        return {"width": 100, "height": 200, "words": [{"t": f"p{len(calls)}", "x": 1, "y": 10, "w": 5, "h": 5}]}

    real = o.ocr_words
    monkeypatch.setattr(o, "ocr_words", fake)
    res = real(_pdf(["a", "b"]), ".pdf")
    assert [w["t"] for w in res["words"]] == ["p1", "p2"]
    assert res["words"][1]["y"] > res["words"][0]["y"] + 200
