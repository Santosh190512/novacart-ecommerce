from django.urls import path
from .views import (
    CartClearView,
    CartDetailView,
    CartItemAddView,
    CartItemDetailView,
    CartMergeView,
)

app_name = "cart"

urlpatterns = [
    path("", CartDetailView.as_view(), name="detail"),
    path("items/", CartItemAddView.as_view(), name="item-add"),
    path("items/<uuid:public_id>/", CartItemDetailView.as_view(), name="item-detail"),
    path("clear/", CartClearView.as_view(), name="clear"),
    path("merge/", CartMergeView.as_view(), name="merge"),
]
