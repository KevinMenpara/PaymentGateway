from django.urls import path

from . import views

urlpatterns = [
    path("<uuid:transaction_id>/<int:amount>/", views.pay, name="pay"),
    path("done/<uuid:transaction_id>/", views.payment_done, name="paymentDone"),
    path("error/", views.payment_error, name="paymentError"),
]
