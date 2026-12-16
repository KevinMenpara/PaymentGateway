import uuid
from datetime import date, timedelta

from django.test import TestCase
from django.urls import reverse

from signUpLogin.models import User
from signUpLogin.views import SESSION_USER

from .models import Payment


class PaymentTests(TestCase):
    def setUp(self):
        self.user = User.objects.create(
            name="Asha Patel",
            email="asha@example.com",
            password="unused",
            dob=date(1995, 5, 5),
            expiry=date.today() + timedelta(days=365),
            ammount=500,
        )
        self.tx = uuid.uuid4()

    def log_in(self, user=None):
        session = self.client.session
        session[SESSION_USER] = (user or self.user).id
        session.save()

    def url(self, amount=200, tx=None):
        return reverse("pay", kwargs={"transaction_id": tx or self.tx, "amount": amount})

    def pay(self, amount=200, dob="1995-05-05", tx=None):
        return self.client.post(self.url(amount, tx), {"dob": dob, "payment_method": "paypal"})

    def test_logged_out_user_is_sent_to_log_in_and_brought_back(self):
        response = self.client.get(self.url())
        self.assertRedirects(response, reverse("login"))
        from .views import pending_payment_url

        self.assertEqual(pending_payment_url(self.client.session), self.url())

    def test_payment_deducts_the_balance_once(self):
        self.log_in()
        response = self.pay()
        self.assertRedirects(response, reverse("paymentDone", kwargs={"transaction_id": self.tx}))
        self.user.refresh_from_db()
        self.assertEqual(self.user.ammount, 300)
        payment = Payment.objects.get(transaction_id=self.tx)
        self.assertEqual((payment.amount, payment.status, payment.user), (200, "Completed", self.user))

        # The same link can't be paid twice.
        self.assertRedirects(self.pay(), reverse("paymentError"))
        self.user.refresh_from_db()
        self.assertEqual(self.user.ammount, 300)

    def test_amount_over_balance_is_refused(self):
        self.log_in()
        self.assertRedirects(self.pay(amount=501), reverse("paymentError"))
        self.user.refresh_from_db()
        self.assertEqual(self.user.ammount, 500)
        self.assertFalse(Payment.objects.exists())

    def test_zero_amount_is_refused(self):
        self.log_in()
        self.assertRedirects(self.pay(amount=0), reverse("paymentError"))

    def test_expired_account_cannot_pay(self):
        self.user.expiry = date.today() - timedelta(days=1)
        self.user.save()
        self.log_in()
        self.assertRedirects(self.pay(), reverse("paymentError"))
        self.assertFalse(Payment.objects.exists())

    def test_wrong_date_of_birth_is_limited(self):
        self.log_in()
        for _ in range(4):
            response = self.pay(dob="2000-01-01")
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, "doesn&#x27;t match")
        self.assertRedirects(self.pay(dob="2000-01-01"), reverse("paymentError"))
        self.user.refresh_from_db()
        self.assertEqual(self.user.ammount, 500)

    def test_payer_comes_from_the_session_not_the_url(self):
        other = User.objects.create(
            name="Ravi", email="ravi@example.com", password="unused",
            dob=date(1990, 1, 1), expiry=date.today() + timedelta(days=30), ammount=900,
        )
        self.log_in()
        # An email in the query string (the old flow) is ignored.
        self.client.post(self.url() + "?useremail=ravi@example.com",
                         {"dob": "1995-05-05", "payment_method": "paypal"})
        other.refresh_from_db()
        self.user.refresh_from_db()
        self.assertEqual((other.ammount, self.user.ammount), (900, 300))

    def test_receipt_page_only_for_the_payer(self):
        self.log_in()
        self.pay()
        done = reverse("paymentDone", kwargs={"transaction_id": self.tx})
        self.assertContains(self.client.get(done), "Payment complete")
        other = User.objects.create(
            name="Ravi", email="ravi@example.com", password="unused",
            dob=date(1990, 1, 1), expiry=date.today() + timedelta(days=30), ammount=900,
        )
        self.log_in(other)
        self.assertEqual(self.client.get(done).status_code, 404)

    def test_after_login_and_code_the_user_returns_to_the_payment(self):
        import re

        from django.core import mail

        self.user.set_password("Correct-Horse-9")
        self.user.save()
        self.client.get(self.url())
        self.client.post(reverse("login"), {"email": self.user.email, "password": "Correct-Horse-9"})
        code = re.search(r"\b(\d{6})\b", mail.outbox[-1].body).group(1)
        response = self.client.post(reverse("verify_code"), {"code": code})
        self.assertEqual(response.json()["thank_you_url"], self.url())
        self.assertEqual(self.client.get(self.url()).status_code, 200)
