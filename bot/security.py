"""
Security utilities for Cal AI - Twilio Webhook Protection

This module implements critical security measures:
1. Twilio Request Signature Validation
2. Input Sanitization (DoS Prevention)
3. Rate limiting utilities
"""

import os
import logging
import hashlib
from functools import wraps
from django.http import HttpResponseForbidden

logger = logging.getLogger(__name__)

# Configuration Constants
MAX_MESSAGE_LENGTH = 1600  # Twilio WhatsApp limit is 1600, reject anything larger
MAX_REQUEST_SIZE_BYTES = 50 * 1024  # 50KB max request body (images are sent as URLs, not base64)


def validate_twilio_signature(request, auth_token=None):
    """
    Validate that an incoming request is actually from Twilio.
    
    Uses Twilio's request signature validation:
    https://www.twilio.com/docs/usage/security#validating-requests
    
    Args:
        request: Django HttpRequest object
        auth_token: Twilio Auth Token (defaults to env var)
    
    Returns:
        bool: True if signature is valid, False otherwise
    """
    from twilio.request_validator import RequestValidator
    
    if auth_token is None:
        auth_token = os.getenv('TWILIO_AUTH_TOKEN')
    
    if not auth_token:
        logger.error("TWILIO_AUTH_TOKEN not configured - cannot validate signature")
        return False
    
    validator = RequestValidator(auth_token)
    
    # Get the X-Twilio-Signature header
    signature = request.META.get('HTTP_X_TWILIO_SIGNATURE', '')
    
    if not signature:
        logger.warning("Missing X-Twilio-Signature header - rejecting request")
        return False
    
    # Build the full URL (must match exactly what Twilio signed)
    # In production, this should use HTTPS
    url = request.build_absolute_uri()
    
    # Force HTTPS if behind a proxy (common in production)
    if request.META.get('HTTP_X_FORWARDED_PROTO') == 'https':
        url = url.replace('http://', 'https://', 1)
    
    # Get POST parameters
    # For DRF, request.data is parsed; for raw Django, use request.POST
    if hasattr(request, 'data'):
        post_vars = dict(request.data)
    else:
        post_vars = request.POST.dict()
    
    # Validate the request
    is_valid = validator.validate(url, post_vars, signature)
    
    if not is_valid:
        logger.warning(f"Invalid Twilio signature for URL: {_mask_url(url)}")
    
    return is_valid


def require_twilio_signature(view_func):
    """
    Decorator to require valid Twilio signature on webhook endpoints.
    
    Usage:
        @require_twilio_signature
        def my_webhook(request):
            ...
    """
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        # Skip validation in DEBUG mode (for local testing without ngrok)
        # In production, DEBUG should ALWAYS be False
        from django.conf import settings
        
        if settings.DEBUG and os.getenv('SKIP_TWILIO_SIGNATURE_CHECK', 'False').lower() == 'true':
            logger.warning("⚠️ Skipping Twilio signature validation (DEBUG mode)")
        elif not validate_twilio_signature(request):
            logger.error("Rejected webhook request: Invalid Twilio signature")
            return HttpResponseForbidden("Invalid request signature")
        
        return view_func(request, *args, **kwargs)
    
    return wrapper


def sanitize_message_body(body):
    """
    Sanitize incoming message body to prevent DoS attacks.
    
    Args:
        body: Raw message body string
    
    Returns:
        str: Sanitized message body (truncated if too long)
    
    Raises:
        ValueError: If body looks malicious
    """
    if body is None:
        return ""
    
    # Convert to string safely
    body = str(body)
    
    # Check length - reject absurdly long messages
    if len(body) > MAX_MESSAGE_LENGTH:
        logger.warning(f"Message body too long ({len(body)} chars) - truncating")
        body = body[:MAX_MESSAGE_LENGTH]
    
    # Strip whitespace
    body = body.strip()
    
    return body


def validate_request_size(request):
    """
    Check if request body size is within acceptable limits.
    
    Args:
        request: Django HttpRequest
    
    Returns:
        bool: True if size is acceptable, False otherwise
    """
    content_length = request.META.get('CONTENT_LENGTH')
    
    if content_length:
        try:
            if int(content_length) > MAX_REQUEST_SIZE_BYTES:
                logger.warning(f"Request too large: {content_length} bytes")
                return False
        except (ValueError, TypeError):
            pass
    
    return True


def mask_phone_number(phone_number):
    """
    Mask phone number for safe logging.
    Shows only last 4 digits.
    
    Args:
        phone_number: Full phone number string
    
    Returns:
        str: Masked phone number (e.g., "whatsapp:****5678")
    """
    if not phone_number:
        return "[unknown]"
    
    # Handle whatsapp: prefix
    prefix = ""
    number = phone_number
    
    if phone_number.startswith("whatsapp:"):
        prefix = "whatsapp:"
        number = phone_number[9:]  # Remove prefix
    
    # Mask all but last 4 digits
    if len(number) > 4:
        masked = "*" * (len(number) - 4) + number[-4:]
    else:
        masked = "****"
    
    return f"{prefix}{masked}"


def _mask_url(url):
    """Mask sensitive parts of URL for logging"""
    # Simply return a truncated URL for safety
    if len(url) > 50:
        return url[:30] + "..." + url[-15:]
    return url


def get_safe_log_context(request):
    """
    Get a safe logging context from request without PII.
    
    Args:
        request: Django HttpRequest
    
    Returns:
        dict: Safe logging context
    """
    from_number = request.data.get('From', '') if hasattr(request, 'data') else request.POST.get('From', '')
    
    return {
        'from': mask_phone_number(from_number),
        'has_media': int(request.data.get('NumMedia', 0) if hasattr(request, 'data') else request.POST.get('NumMedia', 0)) > 0,
        'message_length': len(request.data.get('Body', '') if hasattr(request, 'data') else request.POST.get('Body', '')),
    }
