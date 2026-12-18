"""One adapter per source. Each converts raw input into the common schema (EventIn / EntryLogIn)."""
from backend.adapters import biometric, erp_csv, face, ocr_register, rfid

WEBHOOK_ADAPTERS = {"rfid": rfid, "biometric": biometric, "face": face}
ALL = {"rfid": rfid, "biometric": biometric, "face": face, "erp_csv": erp_csv, "ocr_register": ocr_register}
