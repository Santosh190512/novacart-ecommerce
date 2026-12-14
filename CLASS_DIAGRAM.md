# NovaCart — UML Class Diagrams (Domain Models & LLD Patterns)

This dedicated file documents the object-oriented architecture of **NovaCart**:
1. **Domain Models & Database Relationships** (1:1, 1:N, M:N, Self-Referential Tree)
2. **Payment Gateway Architecture** (Strategy, Adapter, Decorator, Singleton, Factory)
3. **Pricing, Repository & Observer Layer** (Strategy, Dependency Injection, Repository, Observer)

---

## 1. Domain Models & Relationships

```mermaid
classDiagram
    class TimeStampedModel {
        <<abstract>>
        +BigAutoField id
        +UUID public_id
        +DateTime created_at
        +DateTime updated_at
    }

    class User {
        +EmailField email
        +CharField role
        +Boolean is_active
        +Boolean is_staff
        +Boolean is_verified
    }

    class UserProfile {
        +CharField first_name
        +CharField last_name
        +CharField phone_number
        +URLField avatar_url
        +full_name() str
    }

    class Address {
        +CharField full_name
        +CharField street_line_1
        +CharField city
        +CharField state
        +CharField postal_code
        +Boolean is_default
    }

    class Category {
        +CharField name
        +SlugField slug
        +Boolean is_active
    }

    class Product {
        +CharField name
        +SlugField slug
        +CharField sku
        +Decimal base_price
        +Decimal discount_price
        +PositiveInt stock_quantity
        +PositiveInt version
        +JSONB attributes
        +effective_price() Decimal
        +in_stock() bool
    }

    class ProductImage {
        +URLField image_url
        +ImageField image_file
        +Boolean is_primary
        +SmallInt display_order
        +resolved_url() str
    }

    class Cart {
        +CharField session_key
        +Boolean is_active
        +subtotal() Decimal
        +shipping_fee() Decimal
        +estimated_tax() Decimal
        +grand_total() Decimal
    }

    class CartItem {
        +PositiveInt quantity
        +unit_price() Decimal
        +line_total() Decimal
    }

    class Order {
        +CharField order_number
        +CharField status
        +CharField payment_status
        +CharField payment_method
        +CharField transaction_id
        +CharField idempotency_key
        +PositiveInt version
        +Decimal subtotal
        +Decimal discount_amount
        +CharField coupon_code
        +Decimal shipping_fee
        +Decimal tax_amount
        +Decimal grand_total
        +JSONB shipping_address_snapshot
        +CharField invoice_number
    }

    class OrderItem {
        +CharField product_name
        +CharField product_sku
        +Decimal unit_price
        +PositiveInt quantity
        +Decimal line_total
    }

    class PaymentTransaction {
        +CharField gateway
        +CharField gateway_order_id
        +CharField transaction_id
        +CharField idempotency_key
        +Decimal amount
        +CharField currency
        +CharField status
        +TextField failure_reason
    }

    class PaymentWebhookEvent {
        +CharField event_id
        +CharField provider
        +CharField event_type
        +CharField order_number
        +Boolean signature_verified
        +CharField status
    }

    class OutboxMessage {
        +CharField event_type
        +CharField aggregate_id
        +CharField idempotency_key
        +CharField status
        +PositiveInt retry_count
        +JSONB payload
    }

    TimeStampedModel <|-- User
    TimeStampedModel <|-- UserProfile
    TimeStampedModel <|-- Address
    TimeStampedModel <|-- Category
    TimeStampedModel <|-- Product
    TimeStampedModel <|-- ProductImage
    TimeStampedModel <|-- Cart
    TimeStampedModel <|-- CartItem
    TimeStampedModel <|-- Order
    TimeStampedModel <|-- OrderItem
    TimeStampedModel <|-- PaymentTransaction
    TimeStampedModel <|-- PaymentWebhookEvent
    TimeStampedModel <|-- OutboxMessage

    User "1" -- "1" UserProfile : has profile
    User "1" -- "0..*" Address : owns
    User "1" -- "0..*" Cart : has active
    User "1" -- "0..*" Order : places

    Category "0..1" -- "0..*" Category : parent / subcategories
    Category "1" -- "0..*" Product : categorizes
    Product "1" -- "0..*" ProductImage : gallery

    Cart "1" *-- "0..*" CartItem : contains
    Product "1" -- "0..*" CartItem : referenced in

    Order "1" *-- "1..*" OrderItem : line snapshots
    Product "1" -- "0..*" OrderItem : historical ref
    Order "1" -- "0..*" PaymentTransaction : payment attempts
```

---

## 2. Payment Gateway LLD (Strategy, Adapter, Decorator, Singleton, Factory)

```mermaid
classDiagram
    class BasePaymentGateway {
        <<interface>>
        +str provider_name
        +create_payment_intent(order) PaymentIntentResult
        +verify_payment(order, payload) PaymentResult
        +refund_payment(order, amount) PaymentResult
        +verify_webhook_signature(raw_body, signature) bool
    }

    class MockCardGateway {
        +str provider_name = "mock_card"
        +create_payment_intent(order) PaymentIntentResult
        +verify_payment(order, payload) PaymentResult
        +refund_payment(order, amount) PaymentResult
    }

    class UpiPaymentGateway {
        +str provider_name = "upi"
        +create_payment_intent(order) PaymentIntentResult
        +verify_payment(order, payload) PaymentResult
        +refund_payment(order, amount) PaymentResult
    }

    class RazorpayGatewayAdapter {
        <<adapter>>
        -str key_id
        -str key_secret
        -str webhook_secret
        +generate_checkout_signature(order_id, payment_id) str
        +create_payment_intent(order) PaymentIntentResult
        +verify_payment(order, payload) PaymentResult
        +verify_webhook_signature(raw_body, signature) bool
    }

    class StripeGatewayAdapter {
        <<adapter>>
        -str secret_key
        -str webhook_secret
        +create_payment_intent(order) PaymentIntentResult
        +verify_payment(order, payload) PaymentResult
        +verify_webhook_signature(raw_body, signature) bool
    }

    class RetryAndLoggingGatewayDecorator {
        <<decorator>>
        -BasePaymentGateway _wrapped
        -int max_retries
        -float base_backoff_sec
        -_execute_with_retry(op, func) Any
        +create_payment_intent(order) PaymentIntentResult
        +verify_payment(order, payload) PaymentResult
        +refund_payment(order, amount) PaymentResult
    }

    class PaymentGatewayRegistry {
        <<singleton>>
        -PaymentGatewayRegistry _instance
        -dict _gateways
        +register(name, gateway_cls) void
        +get_class(name) Type
        +supported_gateways() list
    }

    class PaymentGatewayFactory {
        <<factory>>
        +create(provider_name, with_resilience) BasePaymentGateway
    }

    BasePaymentGateway <|.. MockCardGateway
    BasePaymentGateway <|.. UpiPaymentGateway
    BasePaymentGateway <|.. RazorpayGatewayAdapter
    BasePaymentGateway <|.. StripeGatewayAdapter
    BasePaymentGateway <|.. RetryAndLoggingGatewayDecorator
    RetryAndLoggingGatewayDecorator o-- BasePaymentGateway : wraps
    PaymentGatewayFactory ..> PaymentGatewayRegistry : resolves class
    PaymentGatewayFactory ..> RetryAndLoggingGatewayDecorator : instantiates
```

---

## 3. Pricing Strategy, Repository & Observer Architecture

```mermaid
classDiagram
    class BaseDiscountStrategy {
        <<interface>>
        +calculate_discount(subtotal) Decimal
    }

    class NoDiscountStrategy {
        +calculate_discount(subtotal) Decimal
    }

    class PercentageDiscountStrategy {
        -Decimal percentage
        -Decimal max_discount
        +calculate_discount(subtotal) Decimal
    }

    class FlatDiscountStrategy {
        -Decimal amount
        -Decimal min_subtotal
        +calculate_discount(subtotal) Decimal
    }

    class DiscountStrategyFactory {
        <<factory>>
        +from_coupon(coupon_code) tuple
    }

    class OrderPricingCalculator {
        -BaseDiscountStrategy discount_strategy
        +calculate(subtotal) PriceBreakdown
    }

    class ProductRepository {
        <<repository>>
        +lock_products_in_deterministic_order(ids) dict
        +update_stock_optimistically(id, expected_version, new_stock) Product
    }

    class OrderRepository {
        <<repository>>
        +get_by_idempotency_key(key) Order
        +get_with_details(order_id) Order
        +lock_by_id(order_id) Order
        +update_status_optimistically(id, expected_version, status) Order
    }

    class OrderObserver {
        <<interface>>
        +handle(event) void
    }

    class AsyncNotificationObserver {
        +handle(event) void
    }

    class InvoiceGenerationObserver {
        +handle(event) void
    }

    class PostOrderAnalyticsObserver {
        +handle(event) void
    }

    class OrderEventDispatcher {
        <<subject>>
        -list~OrderObserver~ _observers
        +subscribe(observer) void
        +unsubscribe(observer) void
        +notify(event) void
    }

    BaseDiscountStrategy <|.. NoDiscountStrategy
    BaseDiscountStrategy <|.. PercentageDiscountStrategy
    BaseDiscountStrategy <|.. FlatDiscountStrategy
    DiscountStrategyFactory ..> BaseDiscountStrategy : creates
    OrderPricingCalculator o-- BaseDiscountStrategy : injects

    OrderObserver <|.. AsyncNotificationObserver
    OrderObserver <|.. InvoiceGenerationObserver
    OrderObserver <|.. PostOrderAnalyticsObserver
    OrderEventDispatcher o-- OrderObserver : notifies on commit
```
