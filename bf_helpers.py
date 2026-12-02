"""Shared parsing helpers and measure definitions (Table 1 of the field note).

Constants and functions are copied unchanged from the analysis code used for
the paper. They need pandas only. extract_entities needs no other packages.
"""
from __future__ import annotations

import re
import socket
import struct
from typing import Any

import pandas as pd

LOOPBACK_HEX = "0x7f000009"
# Email provider categories used for Table 7 (general webmail and privacy-focused).
RECONSTRUCTED_MAINSTREAM_DOMAINS = {
    "gmail.com",
    "googlemail.com",
    "yahoo.com",
    "hotmail.com",
    "outlook.com",
    "live.com",
    "icloud.com",
    "aol.com",
    "mail.com",
}
RECONSTRUCTED_PRIVACY_DOMAINS = {
    "proton.me",
    "protonmail.com",
    "protonmail.ch",
    "pm.me",
    "tutanota.com",
    "tutamail.com",
    "tuta.io",
    "cock.li",
    "mailfence.com",
    "riseup.net",
    "dnmx.org",
    "dnmx.su",
}

INVALID_TELEGRAM_HANDLES = {
    "bot",
    "channel",
}

NOTEPAD_DIRECT_CONTACT_PATTERNS = {
    "email": r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
    "telegram": r"(?i)t\.me/|telegram[:\s]+@?[A-Za-z0-9_]{5,32}",
    "crypto": r"0x[a-fA-F0-9]{40}|[13][a-km-zA-HJ-NP-Z1-9]{25,34}",
    "pgp": r"(?i)-----begin pgp|\bpgp\b",
    "session": r"(?i)session[:\s]+[0-9a-f]{20,}",
    "jabber": r"(?i)\bxmpp\b|\bjabber\b",
    "discord": r"(?i)discord(?:\.gg)?[:\s/]*[A-Za-z0-9_#]+",
    "matrix": r"@[a-zA-Z0-9_=/-]+:[a-zA-Z0-9.-]+",
}

NOTEPAD_EXCLUSION_PATTERNS = [
    r"(?i)if you are reading this, it means the database is public",
]


def to_ip_string(value: Any) -> str | None:
    try:
        if pd.isna(value):
            return None
        if isinstance(value, str):
            value = value.strip()
            if not value:
                return None
            if value.lower().startswith("0x"):
                value = int(value, 16)
            else:
                value = int(value)
        else:
            value = int(value)
        if value < 0 or value > 0xFFFFFFFF:
            return None
        return socket.inet_ntoa(struct.pack("!I", value))
    except (OSError, OverflowError, TypeError, ValueError, struct.error):
        return None


def normalize_hex(value: Any) -> str | None:
    try:
        if pd.isna(value):
            return None
        if isinstance(value, str):
            value = value.strip()
            if not value:
                return None
            if value.lower().startswith("0x"):
                return value.lower()
            return hex(int(value))
        return hex(int(value))
    except (TypeError, ValueError):
        return None


def parse_socialsites(raw: Any) -> dict[str, str]:
    if pd.isna(raw):
        return {}
    text = str(raw).strip()
    if not text or text == "a:0:{}":
        return {}
    matches = re.findall(r's:\d+:"([^"]+)";s:\d+:"([^"]*)"', text)
    return {key: value for key, value in matches if value}


def normalize_telegram_handle(handle: str | None) -> str | None:
    if not handle:
        return None
    cleaned = handle.strip().lower().lstrip("@")
    cleaned = re.sub(r"[^a-z0-9_]", "", cleaned)
    if not cleaned or cleaned in INVALID_TELEGRAM_HANDLES:
        return None
    if len(cleaned) < 3:
        return None
    return cleaned


def extract_entities(text):
    """Extract entities (contact info) from text using regex patterns."""
    patterns = {
        'Telegram': r'(?i)t\.me\/[a-zA-Z0-9_]+|telegram[:\s]+@?[a-zA-Z0-9_]+',
        'Discord': r'(?i)[a-zA-Z0-9_]+#[0-9]{4}',
        'Jabber_Email': r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}',
        'Crypto_Addr': r'(?i)(0x[a-fA-F0-9]{40}|[13][a-km-zA-HJ-NP-Z1-9]{25,34})',
        'Matrix': r'(?i)@[a-zA-Z0-9_]+:[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}',
        'PGP': r'(?i)-----BEGIN PGP|PGP[:\s]+[A-Z0-9]{16,}'
    }
    
    results = {}
    if pd.isna(text) or str(text).strip() == '':
        return results
    
    text_str = str(text)
    for label, pattern in patterns.items():
        matches = re.findall(pattern, text_str)
        if matches:
            # Deduplicate matches
            unique_matches = list(set(matches))
            results[label] = unique_matches
    
    return results


