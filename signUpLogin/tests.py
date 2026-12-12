import base64
import os
import re
import shutil
import tempfile
from datetime import date, timedelta

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from . import views
from .models import User, UserPDF

SIGNUP = {
    "name": "Asha Patel",
    "email": "asha@example.com",
    "password": "Correct-Horse-9",
    "dob": "1995-05-05",
    "expiry": (date.today() + timedelta(days=365)).isoformat(),
    "ammount": "500",
}


def code_from_last_email():
    return re.search(r"\b(\d{6})\b", mail.outbox[-1].body).group(1)


class PayMeTests(TestCase):
    def setUp(self):
        # Keep generated receipts out of the project directory.
        self.tmp = tempfile.mkdtemp()
        self._storage_location = views.receipt_storage.location
        views.receipt_storage._location = self.tmp
        views.receipt_storage.__dict__.pop("base_location", None)
        views.receipt_storage.__dict__.pop("location", None)

    def tearDown(self):
        views.receipt_storage._location = self._storage_location
        views.receipt_storage.__dict__.pop("base_location", None)
        views.receipt_storage.__dict__.pop("location", None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def sign_up(self, client=None, data=SIGNUP):
        client = client or self.client
        response = client.post(reverse("signUp"), data)
        self.assertEqual(response.status_code, 200, response.content)
        return client.post(reverse("verify_code"), {"code": code_from_last_email()})

    def test_signup_stores_a_password_hash_never_the_password(self):
        response = self.sign_up()
        self.assertTrue(response.json()["success"])
        user = User.objects.get(email=SIGNUP["email"])
        self.assertTrue(user.password.startswith("pbkdf2_sha256$"))
        self.assertNotIn(SIGNUP["password"], user.password)
        self.assertTrue(user.check_password(SIGNUP["password"]))

    def test_session_never_holds_the_plain_password_or_code(self):
        self.client.post(reverse("signUp"), SIGNUP)
        session = self.client.session
        self.assertNotEqual(session["signup_data"]["password"], SIGNUP["password"])
        self.assertNotEqual(session[views.CODE_HASH], code_from_last_email())

    def test_receipt_only_downloads_for_its_owner(self):
        pdf_url = self.sign_up().json()["pdf_url"]

        owner = self.client.get(pdf_url)
        self.assertEqual(owner.status_code, 200)
        self.assertEqual(owner["Content-Type"], "application/pdf")

        anonymous = self.client_class().get(pdf_url)
        self.assertEqual(anonymous.status_code, 403)

        other = self.client_class()
        self.sign_up(other, {**SIGNUP, "email": "ravi@example.com"})
        self.assertEqual(other.get(pdf_url).status_code, 404)

    def test_receipts_are_not_named_predictably(self):
        self.sign_up()
        path = UserPDF.objects.get().pdf_file_path
        self.assertRegex(path, r"^user_\d+_[0-9a-f]{16}_receipt\.pdf$")

    def test_login_gives_the_same_answer_for_unknown_email_and_wrong_password(self):
        self.sign_up()
        unknown = self.client_class().post(reverse("login"), {"email": "nobody@example.com", "password": "x"})
        wrong = self.client_class().post(reverse("login"), {"email": SIGNUP["email"], "password": "wrong"})
        self.assertEqual(unknown.status_code, 401)
        self.assertEqual(wrong.status_code, 401)
        self.assertEqual(unknown.json(), wrong.json())

    def test_login_with_code_starts_a_session(self):
        self.sign_up()
        client = self.client_class()
        response = client.post(reverse("login"), {"email": SIGNUP["email"], "password": SIGNUP["password"]})
        self.assertEqual(response.status_code, 200)
        response = client.post(reverse("verify_code"), {"code": code_from_last_email()})
        self.assertTrue(response.json()["success"])
        self.assertEqual(client.session[views.SESSION_USER], User.objects.get().id)

    def test_code_guesses_are_limited(self):
        self.client.post(reverse("signUp"), SIGNUP)
        real = code_from_last_email()
        wrong = "000000" if real != "000000" else "111111"
        for _ in range(views.MAX_CODE_ATTEMPTS):
            self.assertEqual(self.client.post(reverse("verify_code"), {"code": wrong}).status_code, 400)
        response = self.client.post(reverse("verify_code"), {"code": real})
        self.assertEqual(response.status_code, 429)
        self.assertFalse(User.objects.exists())

    def test_expired_code_is_rejected(self):
        self.client.post(reverse("signUp"), SIGNUP)
        session = self.client.session
        session[views.CODE_EXPIRES] = "2000-01-01T00:00:00+00:00"
        session.save()
        response = self.client.post(reverse("verify_code"), {"code": code_from_last_email()})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.exists())


class LegacyPasswordTests(TestCase):
    KEY = base64.b64encode(os.urandom(32)).decode()

    def test_legacy_encrypted_password_logs_in_once_then_becomes_a_hash(self):
        from .legacy import _encrypt

        with override_settings(ENCRYPTION_KEY=self.KEY):
            stored = _encrypt(_encrypt("Old-Pass-1"))  # how the original app stored it
            user = User.objects.create(
                name="Old", email="old@example.com", password=stored,
                dob=date(1990, 1, 1), expiry=date.today(), ammount=1,
            )
            self.assertFalse(user.check_password("wrong"))
            self.assertTrue(user.check_password("Old-Pass-1"))

        user.refresh_from_db()
        self.assertTrue(user.password.startswith("pbkdf2_sha256$"))
        self.assertTrue(user.check_password("Old-Pass-1"))  # no key needed any more

    def test_legacy_password_without_key_is_rejected(self):
        user = User(password="bm90LWEtaGFzaA==")
        self.assertFalse(user.check_password("anything"))
