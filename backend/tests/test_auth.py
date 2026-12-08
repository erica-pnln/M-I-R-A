import base64
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from fastapi import HTTPException

from app import auth


def access_token(aal):
    claims = base64.urlsafe_b64encode(
        json.dumps({"sub": "user-1", "aal": aal}).encode()
    ).decode().rstrip("=")
    return f"header.{claims}.signature"


class AuthenticatedUserTests(unittest.TestCase):
    def setUp(self):
        self.original_supabase = auth.sb
        self.supabase = SimpleNamespace(
            auth=SimpleNamespace(
                get_user=Mock(
                    return_value=SimpleNamespace(
                        user=SimpleNamespace(id="user-1")
                    )
                )
            )
        )
        auth.sb = self.supabase
        self.addCleanup(setattr, auth, "sb", self.original_supabase)

    def test_require_user_accepts_password_authenticated_aal1_session(self):
        user_id = auth.require_user(f"Bearer {access_token('aal1')}")

        self.assertEqual(user_id, "user-1")

    def test_require_user_accepts_aal2_session(self):
        user_id = auth.require_user(f"Bearer {access_token('aal2')}")

        self.assertEqual(user_id, "user-1")

    def test_require_user_rejects_missing_session(self):
        with self.assertRaises(HTTPException) as raised:
            auth.require_user(None)

        self.assertEqual(raised.exception.status_code, 401)

    def test_require_authenticated_user_accepts_aal1_session(self):
        user_id = auth.require_authenticated_user(f"Bearer {access_token('aal1')}")

        self.assertEqual(user_id, "user-1")

    def test_optional_user_returns_aal1_session(self):
        user_id = auth.optional_user(f"Bearer {access_token('aal1')}")

        self.assertEqual(user_id, "user-1")
