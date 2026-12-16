from django.contrib import admin

from .models import Payment


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("transaction_id", "user", "amount", "payment_method", "status", "payment_time_stamp")
    list_filter = ("status", "payment_method")
    search_fields = ("transaction_id", "user__email")
    readonly_fields = ("transaction_id", "user", "amount", "payment_method", "status", "payment_time_stamp")
