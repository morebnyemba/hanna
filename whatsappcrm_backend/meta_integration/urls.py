# whatsappcrm_backend/meta_integration/urls.py

from django.urls import path, include
from rest_framework.routers import DefaultRouter
from . import views # Imports from meta_integration/views.py

app_name = 'meta_integration'

# Create a router and register our viewsets with it.
# These ViewSets (MetaAppConfigViewSet, WebhookEventLogViewSet) are defined in meta_integration/views.py
router = DefaultRouter()
router.register(r'configs', views.MetaAppConfigViewSet, basename='metaappconfig')
router.register(r'webhook-logs', views.WebhookEventLogViewSet, basename='webhookeventlog')

# The API URLs are now determined automatically by the router.
# Additionally, we include the original webhook path.
urlpatterns = [
    # Path for Meta to send webhook events to our MetaWebhookAPIView
    # This will be accessed via a URL like: /crm-api/meta/webhook/ (defined in project's urls.py)
    path('webhook/', views.MetaWebhookAPIView.as_view(), name='meta_webhook_receiver'),
    # Same view without the trailing slash. Otherwise APPEND_SLASH answers Meta's
    # POST with a 301, Meta follows it as a body-less GET, and every inbound
    # message is dropped as a failed verification (403).
    path('webhook', views.MetaWebhookAPIView.as_view(), name='meta_webhook_receiver_noslash'),

    # Paths for DRF API for managing MetaAppConfig and viewing WebhookEventLog
    # These will be accessible under a prefix like: /crm-api/meta/api/
    # e.g., /crm-api/meta/api/configs/
    # e.g., /crm-api/meta/api/webhook-logs/
    # WhatsApp Business Profile management (admin panel). Before the router include
    # so `business-profile` is never taken for a viewset route.
    path('api/business-profile/', views.WhatsAppBusinessProfileView.as_view(), name='business_profile'),
    path('api/business-profile/photo/', views.WhatsAppBusinessProfilePhotoView.as_view(), name='business_profile_photo'),
    path('api/', include(router.urls)),
]
