"""Register-photo OCR adapter (roadmap).

Planned pipeline: deskew -> row segmentation -> TrOCR for roll numbers -> Siamese CNN comparing each
signature against the person's reference signature -> EventIn(source="ocr", raw_confidence=sig_score).
Signature crops are deleted once verified. Until the models ship, uploads are accepted and queued
but produce no events.
"""
SOURCE = "ocr"
AVAILABLE = False


def parse(_image_bytes: bytes) -> list:
    raise NotImplementedError("OCR register pipeline is on the roadmap; upload stored for later processing.")
