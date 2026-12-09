from unittest.mock import MagicMock, patch
from django.test import TestCase

from .security import (
    MAX_MESSAGE_LENGTH,
    MAX_REQUEST_SIZE_BYTES,
    validate_twilio_signature,
)


class SecurityUtilsTestCase(TestCase):
    """Unit tests for Twilio webhook security helpers."""

    def test_security_limits_defined(self):
        self.assertEqual(MAX_MESSAGE_LENGTH, 1600)
        self.assertEqual(MAX_REQUEST_SIZE_BYTES, 50 * 1024)

    @patch.dict("os.environ", {}, clear=True)
    def test_validate_twilio_signature_fails_without_auth_token(self):
        request = MagicMock()
        self.assertFalse(validate_twilio_signature(request, auth_token=None))

    def test_validate_twilio_signature_fails_without_header(self):
        request = MagicMock()
        request.META = {}
        with patch("twilio.request_validator.RequestValidator"):
            self.assertFalse(validate_twilio_signature(request, auth_token="dummy_token"))
