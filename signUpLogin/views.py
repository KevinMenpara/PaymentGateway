import logging
import secrets
from datetime import timedelta
from io import BytesIO

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.core.mail import send_mail
from django.http import HttpResponse, HttpResponseForbidden, HttpResponseNotFound, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from .forms import UserLoginForm, UserSignupForm
from .models import User, UserPDF

logger = logging.getLogger(__name__)

# Session keys
SESSION_USER = "payme_user_id"
CODE_HASH = "security_code_hash"
CODE_EXPIRES = "security_code_expires_at"
CODE_ATTEMPTS = "security_code_attempts"

CODE_LIFETIME = timedelta(minutes=5)
MAX_CODE_ATTEMPTS = 5

# Receipts live outside MEDIA_ROOT so they are never served as public files;
# only download_pdf can read them, and only for their owner.
receipt_storage = FileSystemStorage(location=settings.BASE_DIR / "private_receipts")


def generate_security_code():
    """A random 6-digit code from a cryptographically secure source."""
    return f"{secrets.randbelow(1_000_000):06d}"


def send_security_code_email(email, security_code):
    """Send the security code via email."""
    send_mail(
        "Your Security Code",
        f"Your security code is {security_code}. It expires in 5 minutes.",
        settings.DEFAULT_FROM_EMAIL,
        [email],
        fail_silently=False,
    )


def _start_verification(request, email):
    """Email a new code and keep only its hash in the session."""
    code = generate_security_code()
    request.session[CODE_HASH] = make_password(code)
    request.session[CODE_EXPIRES] = (timezone.now() + CODE_LIFETIME).isoformat()
    request.session[CODE_ATTEMPTS] = 0
    send_security_code_email(email, code)


def _clear_verification(request):
    for key in (CODE_HASH, CODE_EXPIRES, CODE_ATTEMPTS, "signup_data", "login_data"):
        request.session.pop(key, None)


def _log_in(request, user):
    """Start an authenticated session for this app's own User model."""
    request.session.cycle_key()  # new session id, so a pre-login id can't be reused
    request.session[SESSION_USER] = user.id
    user.save(update_fields=["last_login"])


def signUp(request):
    if request.method == "POST":
        form = UserSignupForm(request.POST)
        if not form.is_valid():
            return JsonResponse({"error": form.errors.as_json()}, status=400)

        data = form.cleaned_data
        try:
            # Keep signup details in the session until the email is verified.
            # The password is hashed here and never stored in plain or reversible form.
            request.session["signup_data"] = {
                "email": data["email"],
                "password": make_password(data["password"]),
                "dob": data["dob"].isoformat(),
                "expiry": data["expiry"].isoformat(),
                "name": data["name"],
                "ammount": data["ammount"],
            }
            request.session.pop("login_data", None)
            _start_verification(request, data["email"])
            return JsonResponse({"success": True, "redirect_url": reverse("verify_code")})
        except Exception as e:
            logger.error(f"Signup error: {e}")
            return JsonResponse({"error": "Failed to process signup. Please try again later."}, status=500)

    return render(request, "signUpLogin/signup.html", {"form": UserSignupForm()})


def login(request):
    if request.method == "POST":
        form = UserLoginForm(request.POST)
        if not form.is_valid():
            return JsonResponse({"error": form.errors.as_json()}, status=400)

        email = form.cleaned_data["email"]
        password = form.cleaned_data["password"]
        user = User.objects.filter(email=email, active=True).first()
        # Same answer whether the email is unknown or the password is wrong,
        # so the login form can't be used to discover registered emails.
        if user is None or not user.check_password(password):
            return JsonResponse({"error": "Invalid email or password."}, status=401)

        try:
            request.session["login_data"] = {"user_id": user.id}
            request.session.pop("signup_data", None)
            _start_verification(request, user.email)
            return JsonResponse({"success": True, "redirect_url": reverse("verify_code")})
        except Exception as e:
            logger.error(f"Login error: {e}")
            return JsonResponse({"error": "Failed to process login. Please try again later."}, status=500)

    return render(request, "signUpLogin/login.html", {"form": UserLoginForm()})


def verify_code(request):
    if request.method != "POST":
        return render(request, "signUpLogin/verify_code.html")

    code_hash = request.session.get(CODE_HASH)
    expires_at = parse_datetime(request.session.get(CODE_EXPIRES) or "")
    if not code_hash or expires_at is None:
        return JsonResponse({"error": "Security code not found. Please start again."}, status=400)

    if timezone.now() > expires_at:
        _clear_verification(request)
        return JsonResponse({"error": "Security code expired. Please start again."}, status=400)

    attempts = request.session.get(CODE_ATTEMPTS, 0) + 1
    request.session[CODE_ATTEMPTS] = attempts
    if attempts > MAX_CODE_ATTEMPTS:
        _clear_verification(request)
        return JsonResponse({"error": "Too many attempts. Please start again."}, status=429)

    if not check_password(request.POST.get("code", ""), code_hash):
        return JsonResponse({"error": "Invalid security code."}, status=400)

    login_data = request.session.get("login_data")
    signup_data = request.session.get("signup_data")
    _clear_verification(request)

    if login_data:
        user = User.objects.filter(id=login_data.get("user_id"), active=True).first()
        if user is None:
            return JsonResponse({"error": "Account not found."}, status=404)
        _log_in(request, user)
        # Back to a payment the user was asked to log in for, if any.
        from payment.views import pending_payment_url

        next_url = pending_payment_url(request.session) or reverse("thankYou")
        return JsonResponse({"success": True, "thank_you_url": next_url})

    if signup_data:
        try:
            if User.objects.filter(email=signup_data["email"]).exists():
                return JsonResponse({"error": "An account with this email already exists."}, status=400)
            user = User.objects.create(
                name=signup_data["name"],
                email=signup_data["email"],
                password=signup_data["password"],  # already hashed in signUp
                dob=parse_date(signup_data["dob"]),
                expiry=parse_date(signup_data["expiry"]),
                ammount=signup_data["ammount"],
            )
            pdf_file_path = generate_user_pdf(user.id)
            UserPDF.objects.create(user=user, pdf_file_path=pdf_file_path)
            _log_in(request, user)
            return JsonResponse(
                {
                    "success": True,
                    "pdf_url": reverse("download_pdf", kwargs={"file_path": pdf_file_path}),
                    "thank_you_url": reverse("thankYou"),
                }
            )
        except Exception as e:
            logger.error(f"Signup data error: {e}")
            return JsonResponse({"error": "Failed to create user. Please try again later."}, status=500)

    return JsonResponse({"error": "Nothing to verify. Please start again."}, status=400)


def thankyou(request):
    return render(request, "signUpLogin/thankyou.html")


def generate_user_pdf(user_id):
    user = User.objects.get(id=user_id)

    buffer = BytesIO()
    p = canvas.Canvas(buffer, pagesize=letter)
    width, height = letter

    p.drawString(100, height - 100, f"Name: {user.name}")
    p.drawString(100, height - 120, f"Email: {user.email}")
    p.drawString(100, height - 140, f"Date of Birth: {user.dob}")
    p.drawString(100, height - 160, f"Expiry Date: {user.expiry}")
    p.drawString(100, height - 180, f"Amount: ${user.ammount}")
    p.drawString(100, height - 200, f"Created At: {user.created_at}")

    p.showPage()
    p.save()

    # A random suffix keeps receipt names unguessable.
    name = f"user_{user_id}_{secrets.token_hex(8)}_receipt.pdf"
    return receipt_storage.save(name, ContentFile(buffer.getvalue()))


def download_pdf(request, file_path):
    """Serve a receipt only to the logged-in user it belongs to."""
    user_id = request.session.get(SESSION_USER)
    if not user_id:
        return HttpResponseForbidden("Log in to download your receipt.")

    receipt = UserPDF.objects.filter(user_id=user_id, pdf_file_path=file_path).first()
    if receipt is None or not receipt_storage.exists(receipt.pdf_file_path):
        return HttpResponseNotFound("Receipt not found.")

    with receipt_storage.open(receipt.pdf_file_path, "rb") as pdf_file:
        response = HttpResponse(pdf_file.read(), content_type="application/pdf")
    response["Content-Disposition"] = 'attachment; filename="payme_receipt.pdf"'
    return response
