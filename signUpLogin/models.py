from django.contrib.auth.hashers import check_password, identify_hasher, make_password
from django.db import models


class User(models.Model):
    name = models.CharField(max_length=255)
    email = models.EmailField(unique=True)
    # A salted password hash from Django's hashers (never the password itself).
    password = models.TextField()
    dob = models.DateField()
    expiry = models.DateField()
    ammount = models.PositiveIntegerField()  # Ensure it's a positive integer
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    last_login = models.DateTimeField(null=True, blank=True, auto_now=True)

    def set_password(self, raw_password):
        """Hash and store a password."""
        self.password = make_password(raw_password)

    def check_password(self, raw_password):
        """Verify a password, upgrading legacy encrypted passwords to a hash."""
        try:
            identify_hasher(self.password)
        except ValueError:
            from .legacy import legacy_password_matches

            if legacy_password_matches(raw_password, self.password):
                self.set_password(raw_password)
                self.save(update_fields=["password"])
                return True
            return False
        return check_password(raw_password, self.password)


class UserPDF(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    pdf_file_path = models.CharField(max_length=200)
