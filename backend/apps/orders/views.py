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
from .tasks import (
    generate_order_invoice_task,
    generate_order_sales_report_task,
    replay_outbox_message,
)


def get_order_or_404(public_id, user, prefetch_details: bool = False) -> Order:
    """Enforces strict IDOR ownership isolation (returns 404 for other users' orders)."""
    qs = Order.objects.prefetch_related("items", "payments") if prefetch_details else Order.objects.all()
    if is_admin_user(user):
        return get_object_or_404(qs, public_id=public_id)
    return get_object_or_404(qs, public_id=public_id, user=user)


class OrderListCreateView(APIView):
    """
    GET  /api/v1/orders/ -> Paginated order history (Customers: own orders; Admins: all).
    POST /api/v1/orders/ -> Atomic checkout with row locking, coupon pricing & Idempotency-Key.
    """
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [OrderRateThrottle]

    def get(self, request):
        if is_admin_user(request.user):
            queryset = Order.objects.all().select_related("user").prefetch_related("items")
        else:
            queryset = Order.objects.filter(user=request.user).prefetch_related("items")

        paginator = StandardResultsSetPagination()
        page = paginator.paginate_queryset(queryset, request)
        serializer = OrderListSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)

    def post(self, request):
        idempotency_key = (
            request.headers.get("Idempotency-Key") or request.data.get("idempotency_key") or ""
        ).strip() or None
        serializer = OrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            order, was_created = create_order_from_cart(
                user=request.user,
                shipping_address_id=serializer.validated_data.get("shipping_address_id"),
                shipping_address_data=serializer.validated_data.get("shipping_address_data"),
                idempotency_key=idempotency_key,
                payment_method=serializer.validated_data.get("payment_method", "mock_card"),
                coupon_code=serializer.validated_data.get("coupon_code"),
            )
        except ValidationError as err:
            return Response(
                {"error": err.message if hasattr(err, "message") else str(err)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        optimized_order = OrderRepository.get_with_details(order.id)
        http_status = status.HTTP_201_CREATED if was_created else status.HTTP_200_OK
        message = "Order placed successfully." if was_created else "Order already placed (idempotent replay)."

        return Response(
            {
                "message": message,
                "was_created": was_created,
                "order": OrderDetailSerializer(optimized_order).data,
            },
            status=http_status,
        )


class OrderDetailView(APIView):
    """GET /api/v1/orders/<uuid:public_id>/ -> Detailed order + items + payment attempts."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, public_id):
        order = get_order_or_404(public_id, request.user, prefetch_details=True)
        return Response(OrderDetailSerializer(order).data, status=status.HTTP_200_OK)


class OrderPaymentIntentView(APIView):
    """
    POST /api/v1/orders/<uuid:public_id>/payment-intent/
    Step 1 of 2-Step Payment: Creates a gateway session/intent (Card, UPI, Razorpay, Stripe)
    with `Idempotency-Key` support and persists an auditable `PaymentTransaction`.
    """
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [OrderRateThrottle]

    def post(self, request, public_id):
        order = get_order_or_404(public_id, request.user)
        serializer = PaymentIntentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        idempotency_key = (request.headers.get("Idempotency-Key") or "").strip() or None

        try:
            payment_txn, client_payload = initiate_payment_intent(
                order=order,
                gateway_name=serializer.validated_data.get("payment_method"),
                idempotency_key=idempotency_key,
            )
        except ValidationError as err:
            return Response(
                {"error": err.message if hasattr(err, "message") else str(err)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {
                "message": "Payment intent created.",
                "payment": PaymentTransactionSerializer(payment_txn).data,
                "intent": client_payload,
            },
            status=status.HTTP_201_CREATED,
        )


class OrderPaymentVerifyView(APIView):
    """
    POST /api/v1/orders/<uuid:public_id>/pay/
    Step 2 of 2-Step Payment: Cryptographically verifies payment through the selected
    payment gateway strategy and updates Order + PaymentTransaction atomically.
    """
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [OrderRateThrottle]

    def post(self, request, public_id):
        order = get_order_or_404(public_id, request.user)
        serializer = OrderPaymentVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        idempotency_key = (request.headers.get("Idempotency-Key") or "").strip() or None

        try:
            verified_order = confirm_order_payment(
                order, serializer.validated_data, idempotency_key=idempotency_key
            )
        except ValidationError as err:
            return Response(
                {"error": err.message if hasattr(err, "message") else str(err)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        optimized_order = OrderRepository.get_with_details(verified_order.id)
        return Response(
            {
                "message": "Payment verified and order confirmed.",
                "order": OrderDetailSerializer(optimized_order).data,
            },
            status=status.HTTP_200_OK,
        )


class PaymentWebhookView(APIView):
    """
    POST /api/v1/orders/webhooks/payment/<str:provider>/
    Public webhook endpoint authenticated via HMAC-SHA256 signature header
    (`X-Webhook-Signature`, `X-Razorpay-Signature`, or `Stripe-Signature`).
    Deduplicates retries idempotently via `PaymentWebhookEvent.event_id`.
    """
    permission_classes = [permissions.AllowAny]
    authentication_classes = []  # Webhooks authenticate via cryptographic HMAC signature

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
            err_msg = err.message if hasattr(err, "message") else str(err)
            code = status.HTTP_401_UNAUTHORIZED if "signature" in err_msg.lower() else status.HTTP_400_BAD_REQUEST
            return Response({"error": err_msg}, status=code)

        return Response(result, status=status.HTTP_200_OK)


class OrderCancelView(APIView):
    """POST /api/v1/orders/<uuid:public_id>/cancel/ -> Cancels order, restores stock & refunds if paid."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, public_id):
        order = get_order_or_404(public_id, request.user)
        try:
            cancelled_order = cancel_order(order, request.user)
        except ValidationError as err:
            return Response(
                {"error": err.message if hasattr(err, "message") else str(err)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        optimized_order = OrderRepository.get_with_details(cancelled_order.id)
        return Response(
            {
                "message": "Order cancelled successfully and inventory restored.",
                "order": OrderDetailSerializer(optimized_order).data,
            },
            status=status.HTTP_200_OK,
        )


class AdminOrderStatusUpdateView(APIView):
    """
    PATCH /api/v1/orders/<uuid:public_id>/status/
    Admin-only status update supporting optional Optimistic Locking (`expected_version`).
    Returns HTTP 409 Conflict if another concurrent request already modified the order.
    """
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
                    order = OrderRepository.update_status_optimistically(
                        order_id=order.id,
                        expected_version=expected_version,
                        new_status=new_status,
                    )
                else:
                    order.status = new_status
                    order.version = order.version + 1
                    order.save(update_fields=["status", "version", "updated_at"])

                outbox_notif = OutboxMessage.objects.create(
                    event_type="order.status_notification",
                    event_version="1.0",
                    aggregate_type="order",
                    aggregate_id=order.order_number,
                    correlation_id=order.idempotency_key or str(order.public_id),
                    payload={
                        "order_id": order.id,
                        "order_number": order.order_number,
                        "new_status": new_status,
                    },
                    idempotency_key=f"outbox-status-{order.order_number}-{new_status}-v{order.version}",
                    status=OutboxStatus.PENDING,
                )
                status_event = OrderDomainEvent(
                    event_name="order.status_updated",
                    order_id=order.id,
                    order_number=order.order_number,
                    metadata={"new_status": new_status, "outbox_notif_id": outbox_notif.id},
                )
                transaction.on_commit(lambda: default_order_dispatcher.notify(status_event))
        except OptimisticLockConflictError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_409_CONFLICT)

        optimized_order = OrderRepository.get_with_details(order.id)
        return Response(
            {
                "message": f"Order status updated to '{order.get_status_display()}'.",
                "order": OrderDetailSerializer(optimized_order).data,
            },
            status=status.HTTP_200_OK,
        )


class OrderReportView(APIView):
    """Admin-only sync/async sales analytics report (ReportRateThrottle: 5/min)."""
    permission_classes = [permissions.IsAuthenticated, IsAdminRoleOnly]
    throttle_classes = [ReportRateThrottle]

    def post(self, request):
        async_task = generate_order_sales_report_task.delay(user_id=request.user.id)
        return Response(
            {
                "message": "Sales report generation task enqueued successfully.",
                "task_id": async_task.id,
                "status": "QUEUED",
            },
            status=status.HTTP_202_ACCEPTED,
        )

    def get(self, request):
        report_data = generate_order_sales_report_task(user_id=request.user.id)
        return Response(report_data, status=status.HTTP_200_OK)


class OrderInvoiceView(APIView):
    """GET/POST /api/v1/orders/<uuid:public_id>/invoice/ -> IDOR-protected tax invoice."""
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
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request, public_id):
        order = get_order_or_404(public_id, request.user)
        async_task = generate_order_invoice_task.delay(order.id)
        return Response(
            {
                "message": "Invoice generation task enqueued.",
                "order_number": order.order_number,
                "task_id": async_task.id,
                "status": "QUEUED",
            },
            status=status.HTTP_202_ACCEPTED,
        )


class AdminOutboxListView(APIView):
    """GET /api/v1/orders/outbox/?status=failed -> Inspect Transactional Outbox & DLQ events."""
    permission_classes = [permissions.IsAuthenticated, IsAdminRoleOnly]

    def get(self, request):
        queryset = OutboxMessage.objects.all().order_by("-created_at")
        status_filter = request.query_params.get("status", "").strip().lower()
        if status_filter:
            queryset = queryset.filter(status=status_filter)
        aggregate_id = request.query_params.get("aggregate_id", "").strip()
        if aggregate_id:
            queryset = queryset.filter(aggregate_id=aggregate_id)

        paginator = StandardResultsSetPagination()
        page = paginator.paginate_queryset(queryset, request)
        return paginator.get_paginated_response(OutboxMessageSerializer(page, many=True).data)


class AdminOutboxReplayView(APIView):
    """POST /api/v1/orders/outbox/<uuid:public_id>/replay/ -> Replay failed outbox event."""
    permission_classes = [permissions.IsAuthenticated, IsAdminRoleOnly]

    def post(self, request, public_id):
        outbox_msg = get_object_or_404(OutboxMessage, public_id=public_id)
        result = replay_outbox_message(outbox_msg)
        http_status = status.HTTP_200_OK if result["replayed"] else status.HTTP_400_BAD_REQUEST
        return Response(result, status=http_status)


class AdminWebhookLogListView(APIView):
    """GET /api/v1/orders/webhooks/logs/ -> Admin-only audit view of received payment webhooks."""
    permission_classes = [permissions.IsAuthenticated, IsAdminRoleOnly]

    def get(self, request):
        queryset = PaymentWebhookEvent.objects.all().order_by("-created_at")
        provider = request.query_params.get("provider", "").strip().lower()
        if provider:
            queryset = queryset.filter(provider=provider)
        paginator = StandardResultsSetPagination()
        page = paginator.paginate_queryset(queryset, request)
        return paginator.get_paginated_response(PaymentWebhookEventSerializer(page, many=True).data)
