import hashlib
import json
import re
from typing import Any

PHONE_REGEX = re.compile(r"(?<!\d)(1[3-9]\d)(\d{4})(\d{4})(?!\d)")
EMAIL_REGEX = re.compile(r"([a-zA-Z0-9._%+-])([a-zA-Z0-9._%+-]*)(@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})")
ID_CARD_REGEX = re.compile(r"(?<!\d)(\d{4})(\d{10})(\d{3}[\dXx])(?!\d)")

PHONE_FIELD_KEYWORDS = ("phone", "mobile", "tel")
EMAIL_FIELD_KEYWORDS = ("email", "mail")
ID_CARD_FIELD_KEYWORDS = ("id_card", "idcard", "identity_no")
ADDRESS_FIELD_KEYWORDS = ("address", "shipping_address", "home_address")
BANK_FIELD_KEYWORDS = ("bank_card", "card_no", "account_no")


def compute_args_hash(arguments: dict[str, Any]) -> str:
    canonical = json.dumps(arguments, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _mask_phone(value: str) -> str:
    return PHONE_REGEX.sub(r"\1****\3", value)


def _mask_email(value: str) -> str:
    return EMAIL_REGEX.sub(r"\1***\3", value)


def _mask_id_card(value: str) -> str:
    return ID_CARD_REGEX.sub(r"\1**********\3", value)


def _mask_address(value: str) -> str:
    if len(value) <= 6:
        return value[:2] + "****"
    return value[:6] + "****"


def _mask_bank_card(value: str) -> str:
    if len(value) <= 8:
        return "****"
    return value[:4] + "********" + value[-4:]


def mask_pii_text(text: str) -> str:
    masked = _mask_id_card(text)
    masked = _mask_phone(masked)
    masked = _mask_email(masked)
    return masked


def mask_pii_data(data: Any, *, field_name: str | None = None) -> Any:
    if isinstance(data, dict):
        return {k: mask_pii_data(v, field_name=str(k)) for k, v in data.items()}
    if isinstance(data, list):
        return [mask_pii_data(item, field_name=field_name) for item in data]
    if isinstance(data, str):
        key = (field_name or "").lower()
        if any(kw in key for kw in ID_CARD_FIELD_KEYWORDS):
            return _mask_id_card(data) if ID_CARD_REGEX.search(data) else (data[:4] + "**********" + data[-4:] if len(data) >= 10 else "****")
        if any(kw in key for kw in PHONE_FIELD_KEYWORDS):
            return _mask_phone(data) if PHONE_REGEX.search(data) else (data[:3] + "****" + data[-4:] if len(data) >= 7 else "****")
        if any(kw in key for kw in EMAIL_FIELD_KEYWORDS):
            return _mask_email(data)
        if any(kw in key for kw in ADDRESS_FIELD_KEYWORDS):
            return _mask_address(data)
        if any(kw in key for kw in BANK_FIELD_KEYWORDS):
            return _mask_bank_card(data)
        return mask_pii_text(data)
    return data
