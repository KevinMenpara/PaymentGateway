from django.db import models

from signUpLogin.models import User


class Payment(models.Model):
    STATUS_CHOICES = [
        ("Completed", "Completed"),
        ("Failed", "Failed"),
    ]
    METHOD_CHOICES = [
        ("credit_card", "Credit card"),
        ("paypal", "PayPal"),
        ("bank_transfer", "Bank transfer"),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="payments")
    amount = models.PositiveIntegerField()
    payment_time_stamp = models.DateTimeField(auto_now_add=True)
    payment_method = models.CharField(max_length=20, choices=METHOD_CHOICES)
    # Chosen by the merchant; unique, so the same payment link can't be paid twice.
    transaction_id = models.UUIDField(unique=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="Completed")

    class Meta:
        ordering = ["-payment_time_stamp"]

    def __str__(self):
        return f"{self.transaction_id} ({self.amount}, {self.status})"
