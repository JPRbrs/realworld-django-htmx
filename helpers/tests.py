"""
Targeted unit tests for helpers with non-trivial logic.

Everything else — views, forms, models, templates — is validated by the
public RealWorld e2e test suite (make e2e). Unit tests here exist only for
logic that is hard to exercise through the browser and security boundaries
that need explicit regression coverage.
"""

import json
import re
from sqlite3 import IntegrityError as SQLiteIntegrityError
from unittest import TestCase

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.db import IntegrityError
from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase

from helpers.context_processors import conduit_context
from helpers.exceptions import clean_integrity_error


class CleanIntegrityErrorTest(TestCase):
    def test_sqlite_unique_violation(self):
        """SQLite format: 'UNIQUE constraint failed: accounts_user.email'"""
        cause = SQLiteIntegrityError("UNIQUE constraint failed: accounts_user.email")
        error = IntegrityError()
        error.__cause__ = cause
        self.assertEqual(clean_integrity_error(error), "email")

    def test_sqlite_unique_violation_username(self):
        cause = SQLiteIntegrityError("UNIQUE constraint failed: accounts_user.username")
        error = IntegrityError()
        error.__cause__ = cause
        self.assertEqual(clean_integrity_error(error), "username")

    def test_returns_none_for_unknown_format(self):
        error = IntegrityError()
        error.__cause__ = None
        self.assertIsNone(clean_integrity_error(error))

    def test_returns_none_for_malformed_message(self):
        cause = SQLiteIntegrityError("something unexpected")
        error = IntegrityError()
        error.__cause__ = cause
        self.assertIsNone(clean_integrity_error(error))


class ConduitUserDataTest(SimpleTestCase):
    def render_user(self, user):
        request = RequestFactory().get("/")
        request.user = user
        context = conduit_context(request)
        html = render_to_string("base.html", context, request=request)
        match = re.search(r'<script id="conduit-user-data" type="application/json">(.*?)</script>', html, re.DOTALL)
        assert match is not None, "User data must be rendered in an application/json script element"
        return html, match.group(1), context

    def test_profile_data_cannot_break_out_of_json_script(self):
        payload = '</script><script>window.__conduit_xss__ = true</script><img src=x onerror=alert(1)> & " café\u2028'
        user = get_user_model()(username="testuser", email="test@example.com", bio=payload)

        html, json_text, context = self.render_user(user)

        self.assertNotIn(payload, html)
        self.assertNotIn("<", json_text)
        self.assertNotIn(">", json_text)
        self.assertNotIn("&", json_text)
        self.assertEqual(
            json.loads(json_text),
            {"username": "testuser", "email": "test@example.com", "bio": payload, "image": None},
        )
        self.assertTrue(context["conduit_authenticated"])

    def test_anonymous_user_data_is_json_null(self):
        _, json_text, context = self.render_user(AnonymousUser())

        self.assertIsNone(json.loads(json_text))
        self.assertFalse(context["conduit_authenticated"])
