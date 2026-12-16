"""Pay a merchant from the logged-in user's PayMe balance.

A merchant sends the customer to /pay/<transaction_id>/<amount>/. If the
customer isn't logged in, the request is remembered in the (server-side)
session and they are sent to log in; after the emailed code they come back
here. The payer is always the logged-in user from the session, never an
email address taken from the URL.
"""
from django.db import IntegrityError, transaction
from django.db.models import F
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from signUpLogin.models import User
from signUpLogin.views import SESSION_USER

from .forms import PaymentForm
from .models import Payment

PENDING = "pending_payment"
DOB_ATTEMPTS = "payment_dob_attempts"
MAX_DOB_ATTEMPTS = 5


def pending_payment_url(session):
    """Where to send a user after login if a payment is waiting for them."""
    pending = session.get(PENDING)
    if not pending:
        return None
    return reverse("pay", kwargs=pending)


def _fail(request):
    request.session.pop(PENDING, None)
    request.session.pop(DOB_ATTEMPTS, None)
    return redirect("paymentError")


def pay(request, transaction_id, amount):
    if amount <= 0:
        return redirect("paymentError")
    if Payment.objects.filter(transaction_id=transaction_id).exists():
        return redirect("paymentError")

    user_id = request.session.get(SESSION_USER)
    user = User.objects.filter(id=user_id, active=True).first() if user_id else None
    if user is None:
        request.session[PENDING] = {"transaction_id": str(transaction_id), "amount": amount}
        return redirect("login")

    form = PaymentForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if form.cleaned_data["dob"] != user.dob:
            attempts = request.session.get(DOB_ATTEMPTS, 0) + 1
            request.session[DOB_ATTEMPTS] = attempts
            if attempts >= MAX_DOB_ATTEMPTS:
                return _fail(request)
            form.add_error("dob", "That date of birth doesn't match your account.")
        else:
            try:
                with transaction.atomic():
                    # Lock the row so two tabs can't spend the same balance.
                    payer = User.objects.select_for_update().get(id=user.id)
                    if payer.expiry < timezone.localdate() or amount > payer.ammount:
                        return _fail(request)
                    User.objects.filter(id=payer.id).update(ammount=F("ammount") - amount)
                    Payment.objects.create(
                        user=payer,
                        amount=amount,
                        payment_method=form.cleaned_data["payment_method"],
                        transaction_id=transaction_id,
                        status="Completed",
                    )
            except IntegrityError:  # paid already (same transaction id)
                return _fail(request)
            request.session.pop(PENDING, None)
            request.session.pop(DOB_ATTEMPTS, None)
            return redirect("paymentDone", transaction_id=transaction_id)

    return render(
        request,
        "payment/payment.html",
        {"form": form, "amount": amount, "transaction_id": transaction_id, "user": user},
    )


def payment_done(request, transaction_id):
    user_id = request.session.get(SESSION_USER)
    if not user_id:
        return redirect("login")
    payment = get_object_or_404(Payment, transaction_id=transaction_id, user_id=user_id)
    return render(request, "payment/done.html", {"payment": payment})


def payment_error(request):
    return render(request, "payment/paymentError.html")
