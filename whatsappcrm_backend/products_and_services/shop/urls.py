from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register(r'admin/delivery-zones', views.DeliveryZoneAdminViewSet, basename='shop-delivery-zone')
router.register(r'admin/pickup-locations', views.PickupLocationAdminViewSet, basename='shop-pickup-location')

app_name = 'shop_api'

urlpatterns = [
    path('products/', views.products, name='products'),
    path('products/<int:pk>/', views.product_detail, name='product-detail'),
    path('suggest/', views.search_suggest, name='suggest'),
    path('sections/', views.sections, name='sections'),
    path('home/', views.home, name='home'),
    path('sitemap/', views.sitemap_entries, name='sitemap'),
    path('cart/', views.cart_view, name='cart'),
    path('cart/items/', views.cart_add, name='cart-add'),
    path('cart/items/<int:item_id>/', views.cart_item, name='cart-item'),
    path('cart/coupon/', views.cart_coupon, name='cart-coupon'),
    path('checkout/options/', views.checkout_options, name='checkout-options'),
    path('checkout/quote/', views.checkout_quote, name='checkout-quote'),
    path('checkout/', views.checkout, name='checkout'),
    path('orders/lookup/', views.order_lookup, name='order-lookup'),
    path('orders/<str:order_number>/', views.order_status, name='order-status'),
    path('orders/<str:order_number>/pay/', views.order_pay, name='order-pay'),
    path('admin/funnel/', views.funnel, name='funnel'),
    path('', include(router.urls)),
]
