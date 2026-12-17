"""Order, payment, webhook, invoice, and outbox API views."""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from common.pagination import StandardResultsSetPagination
from common.permissions import IsAdminRoleOnly, is_admin_user
from common.throttling import OrderRateThrottle, ReportRateThrottle
from .models import Order, OutboxMessage, OutboxStatus, PaymentWebhookEvent
from .observers import OrderDomainEvent, default_order_dispatcher
from .repositories import OptimisticLockConflictError, OrderRepository
from .serializers import (
    OrderCreateSerializer,
    OrderDetailSerializer,
    OrderListSerializer,
    OrderPaymentVerifySerializer,
    OrderStatusUpdateSerializer,
    OutboxMessageSerializer,
    PaymentIntentCreateSerializer,
    PaymentTransactionSerializer,
    PaymentWebhookEventSerializer,
)
from .services import (
    cancel_order,
    confirm_order_payment,
    create_order_from_cart,
    initiate_payment_intent,
    process_payment_webhook,
)
from .tasks import generate_order_invoice_task, generate_order_sales_report_task, replay_outbox_message


def get_order_or_404(public_id, user, prefetch_details: bool = False) -> Order:
    """Return an order only if owned by user (or user is admin) to prevent IDOR."""
    qs = Order.objects.prefetch_related("items", "payments") if prefetch_details else Order.objects.all()
    if is_admin_user(user):
        return get_object_or_404(qs, public_id=public_id)
    return get_object_or_404(qs, public_id=public_id, user=user)


def _error_text(err: ValidationError) -> str:
    return err.message if hasattr(err, "message") else str(err)


def _idempotency_key(request, allow_body: bool = False) -> str | None:
    raw = request.headers.get("Idempotency-Key") or (request.data.get("idempotency_key") if allow_body else "") or ""
    return raw.strip() or None


def _order_payload(order_id: int) -> dict:
    return OrderDetailSerializer(OrderRepository.get_with_details(order_id)).data


class OrderListCreateView(APIView):
    """List user orders or place a new order from the active cart."""
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [OrderRateThrottle]

    def get(self, request):
        qs = (
            Order.objects.select_related("user").prefetch_related("items")
            if is_admin_user(request.user)
            else Order.objects.filter(user=request.user).prefetch_related("items")
        )
        paginator = StandardResultsSetPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response(OrderListSerializer(page, many=True).data)

    def post(self, request):
        serializer = OrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            order, was_created = create_order_from_cart(
                user=request.user,
                shipping_address_id=data.get("shipping_address_id"),
                shipping_address_data=data.get("shipping_address_data"),
                idempotency_key=_idempotency_key(request, allow_body=True),
                payment_method=data.get("payment_method", "mock_card"),
                coupon_code=data.get("coupon_code"),
            )
        except ValidationError as err:
            return Response({"error": _error_text(err)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                "message": "Order placed successfully." if was_created else "Order already placed (idempotent replay).",
                "was_created": was_created,
                "order": _order_payload(order.id),
            },
            status=status.HTTP_201_CREATED if was_created else status.HTTP_200_OK,
        )


class OrderDetailView(APIView):
    """Get a single order with its items and payment history."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, public_id):
        order = get_order_or_404(public_id, request.user, prefetch_details=True)
        return Response(OrderDetailSerializer(order).data)


class OrderPaymentIntentView(APIView):
    """Step 1 of payment: create a gateway payment session."""
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [OrderRateThrottle]

    def post(self, request, public_id):
        order = get_order_or_404(public_id, request.user)
        serializer = PaymentIntentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            txn, client_payload = initiate_payment_intent(
                order=order,
                gateway_name=serializer.validated_data.get("payment_method"),
                idempotency_key=_idempotency_key(request),
            )
        except ValidationError as err:
            return Response({"error": _error_text(err)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                "message": "Payment intent created.",
                "payment": PaymentTransactionSerializer(txn).data,
                "intent": client_payload,
            },
            status=status.HTTP_201_CREATED,
        )


class OrderPaymentVerifyView(APIView):
    """Step 2 of payment: verify payment and confirm the order."""
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [OrderRateThrottle]

    def post(self, request, public_id):
        order = get_order_or_404(public_id, request.user)
        serializer = OrderPaymentVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            order = confirm_order_payment(order, serializer.validated_data, idempotency_key=_idempotency_key(request))
        except ValidationError as err:
            return Response({"error": _error_text(err)}, status=status.HTTP_400_BAD_REQUEST)

        return Response({"message": "Payment verified and order confirmed.", "order": _order_payload(order.id)})


class PaymentWebhookView(APIView):
    """Receive HMAC-signed payment webhooks from Razorpay, Stripe, or Mock."""
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def post(self, request, provider):
        signature = (
            request.headers.get("X-Webhook-Signature")
            or request.headers.get("X-Razorpay-Signature")
            or request.headers.get("Stripe-Signature")
            or ""
        )
        try:
            result = process_payment_webhook(
                provider_name=provider,
                raw_body=request.body,
                signature=signature,
                payload=request.data if isinstance(request.data, dict) else {},
            )
        except ValidationError as err:
            msg = _error_text(err)
            code = status.HTTP_401_UNAUTHORIZED if "signature" in msg.lower() else status.HTTP_400_BAD_REQUEST
            return Response({"error": msg}, status=code)

        return Response(result)


class OrderCancelView(APIView):
    """Cancel an order, restock inventory, and issue a refund if already paid."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, public_id):
        order = get_order_or_404(public_id, request.user)
        try:
            order = cancel_order(order, request.user)
        except ValidationError as err:
            return Response({"error": _error_text(err)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {"message": "Order cancelled successfully and inventory restored.", "order": _order_payload(order.id)}
        )


class AdminOrderStatusUpdateView(APIView):
    """Admin-only status update with optional optimistic version check (409 on conflict)."""
    permission_classes = [permissions.IsAuthenticated, IsAdminRoleOnly]

    def patch(self, request, public_id):
        order = get_object_or_404(Order, public_id=public_id)
        serializer = OrderStatusUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        new_status = serializer.validated_data["status"]
        expected_version = serializer.validated_data.get("expected_version")

        try:
            with transaction.atomic():
                if expected_version is not None:
                    order = OrderRepository.update_status_optimistically(order.id, expected_version, new_status)
                else:
                    order.status = new_status
                    order.version += 1
                    order.save(update_fields=["status", "version", "updated_at"])

                outbox_notif = OutboxMessage.objects.create(
                    event_type="order.status_notification",
                    event_version="1.0",
                    aggregate_type="order",
                    aggregate_id=order.order_number,
                    correlation_id=order.idempotency_key or str(order.public_id),
                    payload={"order_id": order.id, "order_number": order.order_number, "new_status": new_status},
                    idempotency_key=f"outbox-status-{order.order_number}-{new_status}-v{order.version}",
                    status=OutboxStatus.PENDING,
                )
                event = OrderDomainEvent(
                    "order.status_updated",
                    order.id,
                    order.order_number,
                    {"new_status": new_status, "outbox_notif_id": outbox_notif.id},
                )
                transaction.on_commit(lambda: default_order_dispatcher.notify(event))
        except OptimisticLockConflictError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_409_CONFLICT)

        return Response(
            {
                "message": f"Order status updated to '{order.get_status_display()}'.",
                "order": _order_payload(order.id),
            }
        )


class OrderReportView(APIView):
    """Admin sales summary (GET runs immediately, POST queues a Celery job)."""
    permission_classes = [permissions.IsAuthenticated, IsAdminRoleOnly]
    throttle_classes = [ReportRateThrottle]

    def post(self, request):
        task = generate_order_sales_report_task.delay(user_id=request.user.id)
        return Response(
            {"message": "Sales report generation task enqueued successfully.", "task_id": task.id, "status": "QUEUED"},
            status=status.HTTP_202_ACCEPTED,
        )

    def get(self, request):
        return Response(generate_order_sales_report_task(user_id=request.user.id))


class OrderInvoiceView(APIView):
    """Fetch or queue a tax invoice for an order."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, public_id):
        order = get_order_or_404(public_id, request.user, prefetch_details=True)
        if not order.invoice_content:
            generate_order_invoice_task(order.id)
            order.refresh_from_db()
        return Response(
            {
                "order_number": order.order_number,
                "invoice_number": order.invoice_number,
                "invoice_generated_at": order.invoice_generated_at,
                "invoice_content": order.invoice_content,
            }
        )

    def post(self, request, public_id):
        order = get_order_or_404(public_id, request.user)
        task = generate_order_invoice_task.delay(order.id)
        return Response(
            {
                "message": "Invoice generation task enqueued.",
                "order_number": order.order_number,
                "task_id": task.id,
                "status": "QUEUED",
            },
            status=status.HTTP_202_ACCEPTED,
        )


class AdminOutboxListView(APIView):
    """Admin view to inspect pending or failed outbox events."""
    permission_classes = [permissions.IsAuthenticated, IsAdminRoleOnly]

    def get(self, request):
        qs = OutboxMessage.objects.all().order_by("-created_at")
        if status_filter := request.query_params.get("status", "").strip().lower():
            qs = qs.filter(status=status_filter)
        if agg_id := request.query_params.get("aggregate_id", "").strip():
            qs = qs.filter(aggregate_id=agg_id)

        paginator = StandardResultsSetPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response(OutboxMessageSerializer(page, many=True).data)


class AdminOutboxReplayView(APIView):
    """Admin endpoint to replay a failed or pending outbox event."""
    permission_classes = [permissions.IsAuthenticated, IsAdminRoleOnly]

    def post(self, request, public_id):
        msg = get_object_or_404(OutboxMessage, public_id=public_id)
        result = replay_outbox_message(msg)
        return Response(result, status=status.HTTP_200_OK if result["replayed"] else status.HTTP_400_BAD_REQUEST)


class AdminWebhookLogListView(APIView):
    """Admin view to audit received payment webhooks."""
    permission_classes = [permissions.IsAuthenticated, IsAdminRoleOnly]

    def get(self, request):
        qs = PaymentWebhookEvent.objects.all().order_by("-created_at")
        if provider := request.query_params.get("provider", "").strip().lower():
            qs = qs.filter(provider=provider)

        paginator = StandardResultsSetPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response(PaymentWebhookEventSerializer(page, many=True).data)
