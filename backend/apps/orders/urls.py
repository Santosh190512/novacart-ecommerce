from django.urls import path
from .views import (
    AdminOrderStatusUpdateView,
    AdminOutboxListView,
    AdminOutboxReplayView,
    AdminWebhookLogListView,
    OrderCancelView,
    OrderDetailView,
    OrderInvoiceView,
    OrderListCreateView,
    OrderPaymentIntentView,
    OrderPaymentVerifyView,
    OrderReportView,
    PaymentWebhookView,
)

app_name = "orders"

urlpatterns = [
    path("", OrderListCreateView.as_view(), name="list-create"),
    path("reports/", OrderReportView.as_view(), name="reports"),
    path("outbox/", AdminOutboxListView.as_view(), name="outbox-list"),
    path("outbox/<uuid:public_id>/replay/", AdminOutboxReplayView.as_view(), name="outbox-replay"),
    path("webhooks/logs/", AdminWebhookLogListView.as_view(), name="webhook-logs"),
    path("webhooks/payment/<str:provider>/", PaymentWebhookView.as_view(), name="payment-webhook"),
    path("<uuid:public_id>/", OrderDetailView.as_view(), name="detail"),
    path("<uuid:public_id>/invoice/", OrderInvoiceView.as_view(), name="invoice"),
    path("<uuid:public_id>/payment-intent/", OrderPaymentIntentView.as_view(), name="payment-intent"),
    path("<uuid:public_id>/pay/", OrderPaymentVerifyView.as_view(), name="pay"),
    path("<uuid:public_id>/cancel/", OrderCancelView.as_view(), name="cancel"),
    path("<uuid:public_id>/status/", AdminOrderStatusUpdateView.as_view(), name="status-update"),
]
