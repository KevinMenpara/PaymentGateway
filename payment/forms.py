from django import forms

from .models import Payment


class PaymentForm(forms.Form):
    dob = forms.DateField(
        label="Confirm your date of birth",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    payment_method = forms.ChoiceField(choices=Payment.METHOD_CHOICES)
