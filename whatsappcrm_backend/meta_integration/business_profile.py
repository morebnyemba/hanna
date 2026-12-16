"""
WhatsApp Business Profile management (Cloud API).

What customers see when they tap the business in WhatsApp: about text,
description, address, email, websites, category (vertical) and profile photo.

    GET  /{phone-number-id}/whatsapp_business_profile?fields=...
    POST /{phone-number-id}/whatsapp_business_profile   {"messaging_product": "whatsapp", ...}

Profile photos go through Meta's Resumable Upload API first:
    POST /{app-id}/uploads?file_length&file_type   -> {"id": "upload:..."}
    POST /{upload-id}  (raw bytes, file_offset: 0)  -> {"h": "<handle>"}
then the handle is set as `profile_picture_handle`.

The display name is NOT editable through this API: Meta reviews name changes
in WhatsApp Manager.
"""
import logging
import re

import requests
from django.conf import settings
from django.core.validators import validate_email
from django.core.exceptions import ValidationError as DjangoValidationError

logger = logging.getLogger(__name__)

GRAPH = "https://graph.facebook.com"
PROFILE_FIELDS = ['about', 'address', 'description', 'email', 'profile_picture_url', 'websites', 'vertical']
EDITABLE_FIELDS = ['about', 'address', 'description', 'email', 'websites', 'vertical']
TIMEOUT = 30

# Meta's documented limits.
MAX_LEN = {'about': 139, 'address': 256, 'description': 512, 'email': 128}
MAX_WEBSITES = 2
MAX_WEBSITE_LEN = 256
PHOTO_MAX_BYTES = 5 * 1024 * 1024
PHOTO_MIN_SIDE = 192

VERTICALS = {
    'UNDEFINED': 'Not set',
    'OTHER': 'Other',
    'AUTO': 'Automotive',
    'BEAUTY': 'Beauty, Spa and Salon',
    'APPAREL': 'Clothing and Apparel',
    'EDU': 'Education',
    'ENTERTAIN': 'Entertainment',
    'EVENT_PLAN': 'Event Planning and Service',
    'FINANCE': 'Finance and Banking',
    'GROCERY': 'Food and Grocery',
    'GOVT': 'Public Service',
    'HOTEL': 'Hotel and Lodging',
    'HEALTH': 'Medical and Health',
    'NONPROFIT': 'Non-profit',
    'PROF_SERVICES': 'Professional Services',
    'RETAIL': 'Shopping and Retail',
    'TRAVEL': 'Travel and Transportation',
    'RESTAURANT': 'Restaurant',
}


class ProfileError(Exception):
    """A user-facing problem: bad input, missing config, or a Meta API error."""

    def __init__(self, message, status=400, field_errors=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.field_errors = field_errors or {}


def _headers(config):
    return {'Authorization': f'Bearer {config.access_token}'}


def _url(config, path):
    return f"{GRAPH}/{config.api_version}/{path}"


def _raise_for_meta(response, action):
    """Turn a Graph API error into a ProfileError with Meta's own message (never the token)."""
    if response.ok:
        return
    try:
        err = response.json().get('error', {})
    except ValueError:
        err = {}
    message = err.get('error_user_msg') or err.get('message') or f'HTTP {response.status_code}'
    logger.warning("Meta API error during %s: status=%s code=%s subcode=%s message=%s",
                   action, response.status_code, err.get('code'), err.get('error_subcode'), message)
    raise ProfileError(f"WhatsApp rejected the request ({action}): {message}", status=502)


def _request(method, url, action, **kwargs):
    try:
        response = requests.request(method, url, timeout=TIMEOUT, **kwargs)
    except requests.RequestException as exc:
        logger.warning("Network error during %s: %s", action, exc)
        raise ProfileError(f"Could not reach WhatsApp ({action}). Please try again.", status=502)
    _raise_for_meta(response, action)
    return response


def get_profile(config):
    response = _request(
        'GET', _url(config, f"{config.phone_number_id}/whatsapp_business_profile"), 'load profile',
        headers=_headers(config), params={'fields': ','.join(PROFILE_FIELDS)},
    )
    data = (response.json().get('data') or [{}])[0]
    return {field: data.get(field) for field in PROFILE_FIELDS}


def get_phone_identity(config):
    """Display name and number customers see. Best effort: {} if Meta won't say."""
    try:
        response = requests.get(
            _url(config, config.phone_number_id), headers=_headers(config), timeout=TIMEOUT,
            params={'fields': 'verified_name,display_phone_number'},
        )
        if response.ok:
            body = response.json()
            return {'verified_name': body.get('verified_name'),
                    'display_phone_number': body.get('display_phone_number')}
    except (requests.RequestException, ValueError):
        pass
    return {}


def validate_profile_changes(changes):
    """Validate a partial update; returns the cleaned dict to send to Meta."""
    if not isinstance(changes, dict):
        raise ProfileError('Expected a JSON object.')
    unknown = set(changes) - set(EDITABLE_FIELDS)
    if unknown:
        raise ProfileError(f"These fields can't be edited here: {', '.join(sorted(unknown))}.")

    cleaned, errors = {}, {}
    for field in ('about', 'address', 'description', 'email'):
        if field not in changes:
            continue
        value = changes[field]
        if value is None:
            value = ''
        if not isinstance(value, str):
            errors[field] = 'Must be text.'
            continue
        value = value.strip()
        if len(value) > MAX_LEN[field]:
            errors[field] = f'At most {MAX_LEN[field]} characters ({len(value)} given).'
            continue
        if field == 'about' and not value:
            errors[field] = 'About is required by WhatsApp (1–139 characters).'
            continue
        if field == 'email' and value:
            try:
                validate_email(value)
            except DjangoValidationError:
                errors[field] = 'Enter a valid email address.'
                continue
        cleaned[field] = value

    if 'websites' in changes:
        sites = changes['websites'] or []
        if not isinstance(sites, list) or not all(isinstance(s, str) for s in sites):
            errors['websites'] = 'Must be a list of URLs.'
        else:
            sites = [s.strip() for s in sites if s and s.strip()]
            if len(sites) > MAX_WEBSITES:
                errors['websites'] = f'At most {MAX_WEBSITES} websites.'
            elif any(not re.match(r'^https?://[^\s/$.?#].[^\s]*$', s, re.I) for s in sites):
                errors['websites'] = 'Each website must start with http:// or https://.'
            elif any(len(s) > MAX_WEBSITE_LEN for s in sites):
                errors['websites'] = f'Each website must be at most {MAX_WEBSITE_LEN} characters.'
            else:
                cleaned['websites'] = sites

    if 'vertical' in changes:
        if changes['vertical'] not in VERTICALS:
            errors['vertical'] = 'Choose a category from the list.'
        else:
            cleaned['vertical'] = changes['vertical']

    if errors:
        raise ProfileError('Please fix the highlighted fields.', field_errors=errors)
    if not cleaned:
        raise ProfileError('Nothing to update.')
    return cleaned


def update_profile(config, changes):
    cleaned = validate_profile_changes(changes)
    _request(
        'POST', _url(config, f"{config.phone_number_id}/whatsapp_business_profile"), 'update profile',
        headers=_headers(config), json={'messaging_product': 'whatsapp', **cleaned},
    )
    return cleaned


def _detect_image_type(head: bytes):
    if head.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if head.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    return None


def validate_photo(uploaded_file):
    """Check type by content (not the client's claim), size and dimensions. Returns (bytes, mime)."""
    if uploaded_file is None:
        raise ProfileError('Choose an image to upload.')
    if uploaded_file.size > PHOTO_MAX_BYTES:
        raise ProfileError('The image must be 5 MB or smaller.')
    data = uploaded_file.read()
    mime = _detect_image_type(data[:8])
    if mime is None:
        raise ProfileError('The image must be a JPEG or PNG.')
    try:
        from io import BytesIO
        from PIL import Image
        with Image.open(BytesIO(data)) as img:
            width, height = img.size
    except Exception:
        raise ProfileError('That file could not be read as an image.')
    if min(width, height) < PHOTO_MIN_SIDE:
        raise ProfileError(f'The image must be at least {PHOTO_MIN_SIDE}×{PHOTO_MIN_SIDE} pixels '
                           f'(640×640 recommended); this one is {width}×{height}.')
    return data, mime


def resolve_app_id(config):
    """
    The Meta app ID is needed for photo uploads but isn't stored on
    MetaAppConfig. Prefer META_APP_ID from the environment; otherwise ask
    Graph which app the access token belongs to.
    """
    app_id = getattr(settings, 'META_APP_ID', '') or ''
    if app_id:
        return app_id
    try:
        response = requests.get(_url(config, 'app'), headers=_headers(config), timeout=TIMEOUT)
        if response.ok and response.json().get('id'):
            return response.json()['id']
    except (requests.RequestException, ValueError):
        pass
    raise ProfileError(
        "Couldn't determine the Meta App ID needed to upload photos. "
        "Set META_APP_ID in the backend environment and try again.", status=500,
    )


def upload_profile_photo(config, uploaded_file):
    data, mime = validate_photo(uploaded_file)
    app_id = resolve_app_id(config)

    session = _request(
        'POST', _url(config, f"{app_id}/uploads"), 'start photo upload',
        headers=_headers(config),
        params={'file_name': 'profile.jpg' if mime == 'image/jpeg' else 'profile.png',
                'file_length': len(data), 'file_type': mime},
    ).json()
    upload_id = session.get('id')
    if not upload_id:
        raise ProfileError('WhatsApp did not start the photo upload. Please try again.', status=502)

    uploaded = _request(
        'POST', _url(config, upload_id), 'upload photo',
        headers={'Authorization': f'OAuth {config.access_token}', 'file_offset': '0'},
        data=data,
    ).json()
    handle = uploaded.get('h')
    if not handle:
        raise ProfileError('WhatsApp did not return an upload handle. Please try again.', status=502)

    _request(
        'POST', _url(config, f"{config.phone_number_id}/whatsapp_business_profile"), 'set profile photo',
        headers=_headers(config), json={'messaging_product': 'whatsapp', 'profile_picture_handle': handle},
    )
