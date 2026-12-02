"""Conservative telephone metadata handling. Raw caller data is stored separately."""
import re

WITHHELD = {'', 'unknown', 'anonymous', 'restricted', 'unavailable', 'private', 'android-gw'}


def normalize_phone(value, country_code='91'):
    if value is None or value.strip().lower() in WITHHELD:
        return None
    value = value.strip()
    match = re.search(r'(?:sip:|tel:)([^@;>\s]+)', value, re.I)
    if match:
        value = match.group(1)
    if not re.fullmatch(r'\+?[0-9 ()-]+', value):
        return None
    digits = re.sub(r'\D', '', value)
    if value.startswith('00'):
        digits = digits[2:]
        value = '+' + digits
    if not 7 <= len(digits) <= 15:
        return None
    if value.startswith('+'):
        return '+' + digits if digits[0] != '0' else None
    if len(digits) == 10 and country_code:
        return '+' + country_code + digits
    return digits


def dial_digits(number, country_code='91'):
    normalized = normalize_phone(number, country_code)
    prefix = '+' + country_code
    if normalized and normalized.startswith(prefix) and len(normalized[len(prefix):]) == 10:
        return normalized[len(prefix):]
    raise ValueError('This gateway dialplan supports ten-digit domestic numbers only.')
