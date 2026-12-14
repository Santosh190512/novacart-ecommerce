from django.contrib import admin
from .models import Cart, CartItem


class CartItemInline(admin.TabularInline):
    model = CartItem
    extra = 0
    readonly_fields = ["public_id", "product", "quantity", "unit_price", "line_total", "created_at"]
    can_delete = True

    def unit_price(self, obj):
        return f"${obj.unit_price}"

    def line_total(self, obj):
        return f"${obj.line_total}"


@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    list_display = ["id", "public_id", "user", "session_key", "is_active", "total_items", "grand_total", "updated_at"]
    list_filter = ["is_active", "created_at"]
    search_fields = ["user__email", "session_key", "public_id"]
    readonly_fields = ["public_id", "total_items", "subtotal", "shipping_fee", "estimated_tax", "grand_total", "created_at", "updated_at"]
    inlines = [CartItemInline]
