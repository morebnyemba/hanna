"""Phone number normalisation for checkout (Zimbabwe-first, international allowed)."""
import re

_DIGITS = re.compile(r'\D+')


class InvalidPhone(ValueError):
    pass


def normalize_phone(raw: str, default_country: str = '263') -> str:
    """
    Return the number as international digits without '+' (the format Contact
    .whatsapp_id and Paynow use), e.g. '263771234567'.

    Accepts the ways Zimbabweans actually type numbers: '0771 234 567',
    '771234567', '+263 77 123 4567', '263771234567', '00263771234567'.
    A number written with '+' or '00' keeps its own country code, so diaspora
    customers can check out too.
    """
    if raw is None:
        raise InvalidPhone('Phone number is required.')
    text = str(raw).strip()
    if not text:
        raise InvalidPhone('Phone number is required.')
    international = text.startswith('+') or text.startswith('00')
    digits = _DIGITS.sub('', text)
    if text.startswith('00'):
        digits = digits[2:]

    if not international:
        if digits.startswith(default_country):
            pass
        elif digits.startswith('0'):
            digits = default_country + digits[1:]
        elif len(digits) == 9:
            digits = default_country + digits

    if digits.startswith('263'):
        # Zimbabwe: 263 + 9-digit national number (mobile 7X..., landline 2...)
        if len(digits) != 12:
            raise InvalidPhone('Enter a valid Zimbabwe number, e.g. 0771 234 567.')
    elif not (8 <= len(digits) <= 15):
        raise InvalidPhone('Enter a valid phone number including the country code.')
    return digits
