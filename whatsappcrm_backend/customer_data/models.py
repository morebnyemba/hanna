# whatsappcrm_backend/customer_data/models.py

from django.db import models
from django.utils.translation import gettext_lazy as _ # type: ignore
from django.conf import settings
from django.utils import timezone
from conversations.models import Contact
import uuid
# --- ADD THESE IMPORTS ---
from django.db.models import Sum
from decimal import Decimal
# --- END IMPORTS ---

class LeadStatus(models.TextChoices):
    """Defines the choices for the lead status in the sales pipeline."""
    NEW = 'new', _('New')
    CONTACTED = 'contacted', _('Contacted')
    QUALIFIED = 'qualified', _('Qualified')
    PROPOSAL_SENT = 'proposal_sent', _('Proposal Sent')
    NEGOTIATION = 'negotiation', _('Negotiation')
    WON = 'won', _('Won')
    LOST = 'lost', _('Lost')
    ON_HOLD = 'on_hold', _('On Hold')

class InteractionType(models.TextChoices):
    """Defines the types of interactions that can be logged."""
    CALL = 'call', _('Call')
    EMAIL = 'email', _('Email')
    WHATSAPP = 'whatsapp', _('WhatsApp Message')
    MEETING = 'meeting', _('Meeting')
    NOTE = 'note', _('Internal Note')
    OTHER = 'other', _('Other')

class CustomerProfile(models.Model):
    """
    Stores aggregated and specific data about a customer, linked to their Contact record.
    This profile is enriched over time through conversations, forms, and manual entry.
    """
    contact = models.OneToOneField(
        Contact,
        on_delete=models.CASCADE,
        related_name='customer_profile',
        primary_key=True,
        help_text=_("The contact this customer profile belongs to.")
    )
    
    # Basic Info (can be synced or enriched)
    first_name = models.CharField(_("First Name"), max_length=100, blank=True, null=True)
    last_name = models.CharField(_("Last Name"), max_length=100, blank=True, null=True)
    email = models.EmailField(_("Email Address"), max_length=254, blank=True, null=True)
    company = models.CharField(_("Company"), max_length=150, blank=True, null=True)
    role = models.CharField(_("Role/Title"), max_length=100, blank=True, null=True)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='customer_profile',
        help_text=_("Linked auth user for portal access.")
    )
    
    # Location Details
    address_line_1 = models.CharField(_("Address Line 1"), max_length=255, blank=True, null=True)
    address_line_2 = models.CharField(_("Address Line 2"), max_length=255, blank=True, null=True)
    city = models.CharField(_("City"), max_length=100, blank=True, null=True)
    state_province = models.CharField(_("State/Province"), max_length=100, blank=True, null=True)
    postal_code = models.CharField(_("Postal Code"), max_length=20, blank=True, null=True)
    country = models.CharField(_("Country"), max_length=100, blank=True, null=True)
    
    # Sales & Lead Information
    lead_status = models.CharField(
        _("Lead Status"),
        max_length=50,
        choices=LeadStatus.choices,
        default=LeadStatus.NEW,
        db_index=True,
        help_text=_("The current stage of the customer in the sales pipeline.")
    )
    potential_value = models.DecimalField(
        _("Potential Value"),
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        help_text=_("Estimated value of the deal or lifetime value of the customer.")
    )
    acquisition_source = models.CharField(
        _("Acquisition Source"),
        max_length=150, 
        blank=True, 
        null=True, 
        help_text=_("How this customer was acquired, e.g., 'Website Form', 'Cold Call', 'Referral'")
    )
    lead_score = models.IntegerField(
        _("Lead Score"),
        default=0,
        db_index=True,
        help_text=_("A score to qualify leads, can be updated by flow actions.")
    )
    
    # Agent Assignment & Segmentation
    assigned_agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_index=True,
        related_name='assigned_customers',
        help_text=_("The sales or support agent assigned to this customer.")
    )
    tags = models.JSONField(
        _("Tags"),
        default=list, 
        blank=True, 
        help_text=_("Descriptive tags for segmentation, e.g., ['high-priority', 'tech-industry', 'follow-up']")
    )
    
    # Notes & Custom Data
    notes = models.TextField(
        _("Notes"), 
        blank=True, 
        null=True,
        help_text=_("General notes about the customer, their needs, or past interactions.")
    )
    custom_attributes = models.JSONField(
        default=dict,
        blank=True,
        help_text=_("Flexible field for storing custom data collected via forms or integrations.")
    )
    
    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    last_interaction_date = models.DateTimeField(
        _("Last Interaction Date"),
        null=True,
        blank=True,
        db_index=True,
        help_text=_("Timestamp of the last recorded interaction with this customer.")
    )

    def get_full_name(self) -> str | None:
        """Returns the full name of the customer, or None if no name is set."""
        parts = [self.first_name, self.last_name]
        full_name = " ".join(p for p in parts if p)
        return full_name or None

    def __str__(self) -> str:
        """Returns a string representation of the customer profile."""
        display_name = self.get_full_name() or self.contact.name or self.contact.whatsapp_id
        return f"Customer: {display_name}"

    class Meta:
        verbose_name = _("Customer Profile")
        verbose_name_plural = _("Customer Profiles")
        ordering = ['-last_interaction_date', '-updated_at']


class Interaction(models.Model):
    """
    Represents a single interaction with a customer, such as a call, email, or meeting.
    This creates a historical log of all communications.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    customer = models.ForeignKey(
        CustomerProfile,
        on_delete=models.CASCADE,
        related_name='interactions',
        help_text=_("The customer this interaction is associated with.")
    )
    agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='interactions',
        help_text=_("The agent who had the interaction.")
    )
    interaction_type = models.CharField(
        _("Interaction Type"),
        max_length=50,
        choices=InteractionType.choices,
        default=InteractionType.NOTE
    )
    notes = models.TextField(
        _("Notes / Summary"),
        help_text=_("A summary of the interaction, key points, and next steps.")
    )
    created_at = models.DateTimeField(
        _("Interaction Time"),
        default=timezone.now,
        help_text=_("When the interaction occurred.")
    )

    def __str__(self) -> str:
        """Returns a string representation of the interaction."""
        return f"{self.get_interaction_type_display()} with {self.customer} on {self.created_at.strftime('%Y-%m-%d')}"

    def save(self, *args, **kwargs) -> None:
        """
        Overrides the save method to automatically update the related customer's
        `last_interaction_date` field. This ensures the customer profile
        always reflects the latest activity.
        """
        super().save(*args, **kwargs)
        if self.customer:
            # Using update_fields is a performance best practice, as it avoids
            # re-saving all fields and triggering unnecessary database operations.
            self.customer.last_interaction_date = self.created_at
            self.customer.save(update_fields=['last_interaction_date']) # type: ignore

    class Meta:
        verbose_name = _("Interaction")
        verbose_name_plural = _("Interactions")
        ordering = ['-created_at']


class Order(models.Model):
    """
    Represents a sales order with a customer, linking them to
    specific products or services via OrderItems.
    """
    class Stage(models.TextChoices):
        PROSPECTING = 'prospecting', _('Prospecting')
        QUALIFICATION = 'qualification', _('Qualification')
        PROPOSAL = 'proposal', _('Proposal')
        NEGOTIATION = 'negotiation', _('Negotiation')
        CLOSED_WON = 'closed_won', _('Closed Won')
        CLOSED_LOST = 'closed_lost', _('Closed Lost')

    class Source(models.TextChoices):
        MANUAL = 'manual', _('Manual Entry')
        FLOW = 'flow', _('Flow Automation')
        EMAIL_IMPORT = 'email_import', _('Email Import')
        API = 'api', _('API Integration')

    class PaymentStatus(models.TextChoices):
        PENDING = 'pending', _('Pending Payment')
        PAID = 'paid', _('Paid')
        PARTIALLY_PAID = 'partially_paid', _('Partially Paid')
        REFUNDED = 'refunded', _('Refunded')
        NOT_APPLICABLE = 'not_applicable', _('Not Applicable')

    class PaymentMethod(models.TextChoices):
        """Payment method options for orders"""
        PAYNOW_ECOCASH = 'paynow_ecocash', _('Paynow - Ecocash')
        PAYNOW_ONEMONEY = 'paynow_onemoney', _('Paynow - OneMoney')
        PAYNOW_INNBUCKS = 'paynow_innbucks', _('Paynow - Innbucks')
        MANUAL_BANK_TRANSFER = 'manual_bank_transfer', _('Manual - Bank Transfer')
        MANUAL_CASH = 'manual_cash', _('Manual - Cash Payment')
        MANUAL_OTHER = 'manual_other', _('Manual - Other')

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order_number = models.CharField(_("Order Number"), max_length=100, unique=True, blank=True, null=True, help_text=_("Unique order number or reference for this order."))
    name = models.CharField(
        _("Order Name"), max_length=255, help_text=_("e.g., '5kVA Solar Kit for Mr. Smith'"),
        blank=True, null=True
    )
    customer = models.ForeignKey(
        CustomerProfile,
        on_delete=models.SET_NULL,
        related_name='orders',
        null=True,
        blank=True
    )
    stage = models.CharField(
        _("Stage"),
        max_length=50,
        choices=Stage.choices,
        default=Stage.PROSPECTING,
        db_index=True
    )
    payment_status = models.CharField(
        _("Payment Status"),
        max_length=50,
        choices=PaymentStatus.choices,
        default=PaymentStatus.PENDING,
        db_index=True
    )
    source = models.CharField(
        _("Source"), max_length=50, choices=Source.choices,
        default=Source.MANUAL, db_index=True,
        help_text=_("How this order was created in the system.")
    )
    invoice_details = models.JSONField(_("Invoice Details"), null=True, blank=True, help_text=_("Raw JSON data extracted from the invoice attachment."))
    amount = models.DecimalField(
        _("Amount"), max_digits=12, decimal_places=2, help_text=_("The estimated or actual value of the deal."),
        null=True, blank=True
    )
    currency = models.CharField(_("Currency"), max_length=3, default='USD')
    expected_close_date = models.DateField(_("Expected Close Date"), null=True, blank=True)
    payment_method = models.CharField(
        _("Payment Method"),
        max_length=50,
        choices=PaymentMethod.choices,
        blank=True,
        null=True,
        db_index=True,
        help_text=_("The payment method selected by the customer.")
    )
    
    assigned_agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='orders'
    )
    
    # Dispatch tracking
    dispatch_date = models.DateTimeField(
        _("Dispatch Date"),
        null=True,
        blank=True,
        help_text=_("Date and time when the order was dispatched for delivery.")
    )
    tracking_number = models.CharField(
        _("Tracking Number"),
        max_length=100,
        blank=True,
        null=True,
        help_text=_("Delivery tracking number if applicable.")
    )
    
    # Retailer/Branch assignment
    retailer_branch = models.ForeignKey(
        'users.RetailerBranch',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='orders',
        help_text=_("The retailer branch assigned to handle this order.")
    )
    commission_amount = models.DecimalField(
        _("Commission Amount"),
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text=_("Commission earned by the retailer/branch for this order.")
    )
    commission_paid = models.BooleanField(
        _("Commission Paid"),
        default=False,
        help_text=_("Whether the commission has been paid to the retailer.")
    )
    
    notes = models.TextField(_("Notes"), blank=True, null=True)

    # --- Online shop checkout ---
    class SalesChannel(models.TextChoices):
        WEB_SHOP = 'web_shop', _('Web Shop')

    class DeliveryMethod(models.TextChoices):
        DELIVERY = 'delivery', _('Delivery')
        COLLECTION = 'collection', _('Collection')

    sales_channel = models.CharField(
        _("Sales Channel"), max_length=20, choices=SalesChannel.choices, blank=True, default='', db_index=True,
        help_text=_("Set for orders placed through the online shop checkout.")
    )
    contact_name = models.CharField(_("Contact Name"), max_length=255, blank=True, default='')
    contact_phone = models.CharField(_("Contact Phone"), max_length=30, blank=True, default='')
    contact_email = models.EmailField(_("Contact Email"), blank=True, default='')
    delivery_method = models.CharField(
        _("Delivery Method"), max_length=20, choices=DeliveryMethod.choices, blank=True, default=''
    )
    delivery_zone = models.ForeignKey(
        'products_and_services.DeliveryZone', on_delete=models.SET_NULL, null=True, blank=True, related_name='orders'
    )
    pickup_location = models.ForeignKey(
        'products_and_services.PickupLocation', on_delete=models.SET_NULL, null=True, blank=True, related_name='orders'
    )
    delivery_address = models.TextField(_("Delivery Address"), blank=True, default='')
    delivery_city = models.CharField(_("Delivery City / Area"), max_length=120, blank=True, default='')
    delivery_notes = models.TextField(_("Delivery Notes"), blank=True, default='')
    preferred_delivery_time = models.CharField(_("Preferred Delivery Time"), max_length=60, blank=True, default='')
    subtotal_amount = models.DecimalField(_("Subtotal"), max_digits=12, decimal_places=2, null=True, blank=True)
    discount_amount = models.DecimalField(_("Discount"), max_digits=12, decimal_places=2, default=0)
    delivery_fee = models.DecimalField(_("Delivery Fee"), max_digits=10, decimal_places=2, default=0)
    checkout_idempotency_key = models.CharField(
        _("Checkout Idempotency Key"), max_length=64, unique=True, null=True, blank=True,
        help_text=_("Client-generated key; a repeated checkout submit returns this order instead of creating another.")
    )
    reservation_expires_at = models.DateTimeField(
        _("Stock Reserved Until"), null=True, blank=True, db_index=True,
        help_text=_("Unpaid shop orders hold their stock until this time, then are cancelled and the stock returned.")
    )
    stock_released_at = models.DateTimeField(
        _("Stock Released At"), null=True, blank=True,
        help_text=_("When an unpaid order's reserved stock was returned to inventory.")
    )
    attention_reason = models.CharField(
        _("Needs Attention"), max_length=255, blank=True, default='',
        help_text=_("Set when staff must act, e.g. paid after its stock was released and not enough stock remains.")
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # --- ADD THIS METHOD ---
    def update_total_amount(self):
        """
        Recalculates the order's total amount by summing the 'total_amount'
        of all its related OrderItems.
        """
        new_total = self.items.aggregate(
            total=Sum('total_amount')
        )['total'] or Decimal('0.00')
        self.amount = new_total
    def __str__(self):
        return f"Order #{self.order_number or self.id} for {self.customer}"

    class Meta:
        verbose_name = _("Order")
        verbose_name_plural = _("Orders")
        ordering = ['-updated_at']


class OrderItem(models.Model):
    """
    Represents a line item within an Order, linking a specific
    product with a quantity and price.
    """
    MAX_PRODUCT_NAME_DISPLAY_LENGTH = 50
    
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(
        'products_and_services.Product', 
        on_delete=models.PROTECT, # Don't allow deleting a product that's in an order
        related_name='order_items',
        null=True,
        blank=True,
        help_text=_("Product reference. Can be null if product doesn't exist yet.")
    )
    # Fields to store product info when product is not linked
    product_sku = models.CharField(
        _("Product SKU"),
        max_length=255,
        blank=True,
        null=True,
        help_text=_("SKU from invoice when product is not found.")
    )
    product_description = models.TextField(
        _("Product Description"),
        blank=True,
        null=True,
        help_text=_("Description from invoice when product is not found.")
    )
    quantity = models.PositiveIntegerField(_("Quantity"), default=1)
    unit_price = models.DecimalField(
        _("Unit Price"), max_digits=12, decimal_places=2,
        help_text=_("Price of the product at the time the order was placed.")
    )
    # --- ADD THIS FIELD ---
    total_amount = models.DecimalField(
        _("Total Amount"), max_digits=12, decimal_places=2, default=0,
        help_text=_("The total amount for this line item (quantity * unit_price + tax).")
    )
    # --- END FIELD ---
    variant = models.ForeignKey(
        'products_and_services.ProductVariant',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='order_items',
        help_text=_("The product variant ordered, if any.")
    )
    units_assigned = models.PositiveIntegerField(
        _("Units Assigned"),
        default=0,
        help_text=_("Number of SerializedItems assigned to this order line.")
    )
    is_fully_assigned = models.BooleanField(
        _("Fully Assigned"),
        default=False,
        db_index=True,
        help_text=_("Whether all units for this line item have been assigned.")
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        if self.product:
            product_name = self.product.name
        elif self.product_description:
            product_name = self.product_description[:self.MAX_PRODUCT_NAME_DISPLAY_LENGTH]
        elif self.product_sku:
            product_name = f"SKU: {self.product_sku}"
        else:
            product_name = "Unknown Product"
        return f"{self.quantity} x {product_name} for Order {self.order.id}"

class PaymentStatus(models.TextChoices):
    PENDING = 'pending', _('Pending')
    SUCCESSFUL = 'successful', _('Successful')
    FAILED = 'failed', _('Failed')
    CANCELLED = 'cancelled', _('Cancelled')
    AWAITING_DELIVERY = 'awaiting_delivery', _('Awaiting Delivery')
    DELIVERED = 'delivered', _('Delivered')


class Payment(models.Model):
    """
    Represents a payment transaction, typically initiated through a flow
    and processed by a payment gateway like Paynow.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    customer = models.ForeignKey(
        CustomerProfile,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='payments',
        help_text=_("The customer who made the payment.")
    )
    order = models.ForeignKey(
        'Order',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='payments',
        help_text=_("The sales order this payment is for.")
    )
    amount = models.DecimalField(_("Amount"), max_digits=12, decimal_places=2)
    currency = models.CharField(_("Currency"), max_length=3, default='USD')
    status = models.CharField(
        _("Payment Status"), max_length=50, choices=PaymentStatus.choices,
        default=PaymentStatus.PENDING, db_index=True
    )
    payment_method = models.CharField(_("Payment Method"), max_length=50, default='paynow')
    provider_transaction_id = models.CharField(
        _("Provider Transaction ID"), max_length=255, blank=True, null=True, unique=True, db_index=True,
        help_text=_("The unique ID for this transaction from the payment provider (e.g., Paynow poll URL or reference).")
    )
    poll_url = models.CharField(
        _("Paynow Poll URL"), max_length=255, blank=True, null=True,
        help_text=_("The URL to poll for transaction status updates from Paynow.")
    )
    provider_response = models.JSONField(
        _("Provider Response"), default=dict, blank=True,
        help_text=_("The last raw response received from the payment provider.")
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Payment {self.id} for {self.customer} - {self.amount} {self.currency} ({self.get_status_display()})"

    class Meta:
        verbose_name = _("Payment")
        verbose_name_plural = _("Payments")
        ordering = ['-created_at']


class InstallationRequest(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('scheduled', 'Scheduled'),
        ('in_progress', 'In Progress'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ]
    INSTALLATION_TYPES = [
        ('starlink', 'Starlink Installation'),
        ('solar', 'Solar Panel Installation'),
        ('hybrid', 'Hybrid (Starlink + Solar)'),
        ('custom_furniture', 'Custom Furniture Installation'),
        ('residential', 'Residential (Legacy)'),
        ('commercial', 'Commercial (Legacy)'),
    ]
    customer = models.ForeignKey('customer_data.CustomerProfile', on_delete=models.CASCADE, related_name='installation_requests', verbose_name=_("Customer Profile"))
    associated_order = models.ForeignKey(
        Order, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='installation_requests',
        verbose_name=_("Associated Order") # More explicit name
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending', db_index=True)
    installation_type = models.CharField(max_length=50, choices=INSTALLATION_TYPES, db_index=True)
    
    order_number = models.CharField(_("Order Number"), max_length=100, blank=True, null=True, db_index=True)
    assessment_number = models.CharField(_("Assessment Number"), max_length=100, blank=True, null=True, db_index=True)
    full_name = models.CharField(_("Contact Full Name"), max_length=255, help_text=_("Full name of the contact requesting the installation"))
    address = models.TextField(_("Installation Address"))
    
    # Location pin details (same as SiteAssessmentRequest)
    location_latitude = models.DecimalField(
        _("Location Latitude"),
        max_digits=10,
        decimal_places=7,
        blank=True,
        null=True,
        help_text=_("GPS latitude coordinate of the installation site")
    )
    location_longitude = models.DecimalField(
        _("Location Longitude"),
        max_digits=10,
        decimal_places=7,
        blank=True,
        null=True,
        help_text=_("GPS longitude coordinate of the installation site")
    )
    location_name = models.CharField(
        _("Location Name"),
        max_length=500,
        blank=True,
        null=True,
        help_text=_("Name of the location (if provided by WhatsApp)")
    )
    location_address = models.TextField(
        _("Location Address from Pin"),
        blank=True,
        null=True,
        help_text=_("Address associated with the shared location pin")
    )
    location_url = models.URLField(
        _("Location URL"),
        max_length=500,
        blank=True,
        null=True,
        help_text=_("Google Maps or similar URL for the location")
    )
    
    # Legacy fields (deprecated in favor of location_latitude/longitude)
    latitude = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    longitude = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    
    preferred_datetime = models.CharField(_("Preferred Date/Time"), max_length=255)
    contact_phone = models.CharField(_("Contact Phone"), max_length=50)
    branch = models.CharField(_("Branch"), max_length=100, blank=True, null=True)
    sales_person_name = models.CharField(_("Sales Person Name"), max_length=255, blank=True, null=True)
    availability = models.CharField(_("Availability"), max_length=50, blank=True, null=True)
    alternative_contact_name = models.CharField(_("Alternative Contact Name"), max_length=255, blank=True, null=True)
    alternative_contact_number = models.CharField(_("Alternative Contact Number"), max_length=50, blank=True, null=True)
    notes = models.TextField(_("Installation Notes"), blank=True, null=True)
    technicians = models.ManyToManyField(
        'warranty.Technician',
        related_name='installation_requests',
        blank=True,
        help_text=_("The technician(s) assigned to this installation.")
    )
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Installation for {self.full_name} ({self.status})"

class SiteAssessmentRequest(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('scheduled', 'Scheduled'),
        ('assessed', 'Assessed'),
        ('cancelled', 'Cancelled'),
    ]
    ASSESSMENT_TYPE_CHOICES = [
        ('starlink', 'Starlink'),
        ('commercial_solar', 'Commercial Solar System'),
        ('hybrid_starlink_solar', 'Hybrid (Starlink + Solar)'),
        ('custom_furniture', 'Custom Furniture'),
        ('other', 'Other')
    ]
    assessment_id = models.CharField(_("Assessment ID"), max_length=100, unique=True, blank=True, null=True, db_index=True)
    customer = models.ForeignKey('customer_data.CustomerProfile', on_delete=models.CASCADE, related_name='assessment_requests')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending', db_index=True)
    assessment_type = models.CharField(
        _("Assessment Type"),
        max_length=50,
        choices=ASSESSMENT_TYPE_CHOICES,
        default='other',
        db_index=True,
        help_text=_("Purpose of the site assessment e.g. Starlink, Commercial Solar System, Hybrid, Custom Furniture.")
    )
    
    full_name = models.CharField(_("Full Name"), max_length=255)
    company_name = models.CharField(_("Company Name"), max_length=255, blank=True, null=True)
    address = models.TextField(_("Assessment Address"))
    contact_info = models.CharField(_("Contact Info"), max_length=255)
    preferred_day = models.CharField(_("Preferred Day"), max_length=255)
    
    # Location pin details
    location_latitude = models.DecimalField(
        _("Location Latitude"),
        max_digits=10,
        decimal_places=7,
        blank=True,
        null=True,
        help_text=_("GPS latitude coordinate of the site")
    )
    location_longitude = models.DecimalField(
        _("Location Longitude"),
        max_digits=10,
        decimal_places=7,
        blank=True,
        null=True,
        help_text=_("GPS longitude coordinate of the site")
    )
    location_name = models.CharField(
        _("Location Name"),
        max_length=500,
        blank=True,
        null=True,
        help_text=_("Name of the location (if provided by WhatsApp)")
    )
    location_address = models.TextField(
        _("Location Address from Pin"),
        blank=True,
        null=True,
        help_text=_("Address associated with the shared location pin")
    )
    location_url = models.URLField(
        _("Location URL"),
        max_length=500,
        blank=True,
        null=True,
        help_text=_("Google Maps or similar URL for the location")
    )
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Assessment #{self.assessment_id or self.id} for {self.full_name} ({self.assessment_type})"


class SolarCleaningRequest(models.Model):
    """
    Stores customer requests for solar panel cleaning services.
    """
    class RoofType(models.TextChoices):
        TILE = 'tile', _('Tile Roof')
        IBR_METAL = 'ibr_metal', _('IBR / Metal Sheet')
        FLAT_CONCRETE = 'flat_concrete', _('Flat Concrete')
        SHINGLE = 'shingle', _('Shingle Roof')
        OTHER = 'other', _('Other / Not Sure')

    class PanelType(models.TextChoices):
        MONOCRYSTALLINE = 'monocrystalline', _('Monocrystalline')
        POLYCRYSTALLINE = 'polycrystalline', _('Polycrystalline')
        NOT_SURE = 'not_sure', _('Not Sure')

    class Availability(models.TextChoices):
        MORNING = 'morning', _('Morning')
        AFTERNOON = 'afternoon', _('Afternoon')

    class RequestStatus(models.TextChoices):
        NEW = 'new', _('New')
        QUOTED = 'quoted', _('Quoted')
        SCHEDULED = 'scheduled', _('Scheduled')
        COMPLETED = 'completed', _('Completed')
        CANCELLED = 'cancelled', _('Cancelled')

    customer = models.ForeignKey(
        CustomerProfile,
        on_delete=models.CASCADE,
        related_name='solar_cleaning_requests',
        help_text=_("The customer profile of the contact who made the request.")
    )
    status = models.CharField(
        max_length=20,
        choices=RequestStatus.choices,
        default=RequestStatus.NEW,
        db_index=True
    )
    full_name = models.CharField(max_length=255)
    contact_phone = models.CharField(max_length=50)
    roof_type = models.CharField(max_length=50, choices=RoofType.choices)
    panel_type = models.CharField(max_length=50, choices=PanelType.choices)
    panel_count = models.PositiveIntegerField(help_text=_("The number of solar panels to be cleaned."))
    preferred_date = models.CharField(max_length=100, help_text=_("Customer's preferred date as a string."))
    availability = models.CharField(max_length=20, choices=Availability.choices)
    address = models.TextField()
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Cleaning Request for {self.full_name} on {self.preferred_date}"

    class Meta:
        ordering = ['-created_at']
        verbose_name = _("Solar Cleaning Request")
        verbose_name_plural = _("Solar Cleaning Requests")


class JobCard(models.Model):
    """
    Stores information extracted from a service job card.
    """
    class Status(models.TextChoices):
        OPEN = 'open', _('Open')
        IN_PROGRESS = 'in_progress', _('In Progress')
        AWAITING_PARTS = 'awaiting_parts', _('Awaiting Parts')
        RESOLVED = 'resolved', _('Resolved')
        CLOSED = 'closed', _('Closed')

    job_card_number = models.CharField(_("Job Card Number"), max_length=100, unique=True, db_index=True)
    serialized_item = models.ForeignKey(
        'products_and_services.SerializedItem',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='job_cards',
        help_text=_("The specific serialized item that this job card is for.")
    )
    # --- ADD THIS RELATIONSHIP ---
    warranty_claim = models.OneToOneField(
        'warranty.WarrantyClaim',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='job_card',
        help_text=_("The warranty claim that this job card is for, if any.")
    )
    customer = models.ForeignKey(CustomerProfile, on_delete=models.SET_NULL, null=True, blank=True, related_name='job_cards')
    reported_fault = models.TextField(_("Reported Fault"), blank=True, null=True)
    is_under_warranty = models.BooleanField(_("Under Warranty"), default=False)
    creation_date = models.DateField(_("Creation Date"), null=True, blank=True)
    status = models.CharField(_("Status"), max_length=50, choices=Status.choices, default=Status.OPEN, db_index=True)
    job_card_details = models.JSONField(_("Extracted Job Card Details"), null=True, blank=True, help_text=_("Raw JSON data extracted from the document."))
    technician = models.ForeignKey('warranty.Technician', on_delete=models.SET_NULL, null=True, blank=True, related_name='job_cards')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Job Card #{self.job_card_number} for {self.customer or 'Unknown Customer'}"

    class Meta:
        ordering = ['-creation_date', '-created_at']
        verbose_name = _("Job Card")
        verbose_name_plural = _("Job Cards")


class LoanApplication(models.Model):
    """
    Stores customer applications for cash or product loans submitted via WhatsApp flow.
    """
    class LoanType(models.TextChoices):
        CASH = 'cash_loan', _('Cash Loan')
        PRODUCT = 'product_loan', _('Product Loan')

    class EmploymentStatus(models.TextChoices):
        EMPLOYED = 'employed', _('Employed')
        SELF_EMPLOYED = 'self_employed', _('Self-Employed')
        OTHER = 'unemployed', _('Other') # 'unemployed' was the ID, but 'Other' is a safer label

    class ApplicationStatus(models.TextChoices):
        PENDING = 'pending_review', _('Pending Review')
        APPROVED = 'approved', _('Approved')
        REJECTED = 'rejected', _('Rejected')
        IN_PROGRESS = 'in_progress', _('In Progress')

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    customer = models.ForeignKey(
        CustomerProfile,
        on_delete=models.CASCADE,
        related_name='loan_applications',
        help_text=_("The customer profile of the applicant.")
    )
    full_name = models.CharField(_("Full Name"), max_length=255)
    national_id = models.CharField(_("National ID"), max_length=50, blank=True, null=True)
    loan_type = models.CharField(_("Loan Type"), max_length=20, choices=LoanType.choices)
    employment_status = models.CharField(_("Employment Status"), max_length=20, choices=EmploymentStatus.choices)
    monthly_income = models.DecimalField(_("Monthly Income (USD)"), max_digits=12, decimal_places=2, null=True, blank=True)
    requested_amount = models.DecimalField(_("Requested Amount (USD)"), max_digits=12, decimal_places=2, null=True, blank=True)
    product_of_interest = models.CharField(_("Product of Interest"), max_length=255, blank=True, null=True)
    status = models.CharField(
        _("Application Status"),
        max_length=20,
        choices=ApplicationStatus.choices,
        default=ApplicationStatus.PENDING,
        db_index=True
    )
    notes = models.TextField(_("Internal Notes"), blank=True, null=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Loan Application for {self.full_name} ({self.get_status_display()})"

    class Meta:
        ordering = ['-created_at']
        verbose_name = _("Loan Application")
        verbose_name_plural = _("Loan Applications")


class ClientClaimToken(models.Model):
    """
    One-time claim tokens for clients to self-register and claim their ISR installation.
    Admin generates a unique link, shares with client, client uses it to create account.
    """
    token = models.CharField(
        _("Claim Token"),
        max_length=64,
        unique=True,
        db_index=True,
        help_text=_("Unique token for claiming an installation")
    )
    installation_system_record = models.ForeignKey(
        'installation_systems.InstallationSystemRecord',
        on_delete=models.CASCADE,
        related_name='claim_tokens',
        help_text=_("The installation system record this claim is for")
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='generated_claim_tokens',
        help_text=_("The admin user who generated this token")
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(
        _("Expires At"),
        help_text=_("Token expires 30 days after creation")
    )
    
    # Single-use tracking
    claimed = models.BooleanField(
        _("Claimed"),
        default=False,
        db_index=True,
        help_text=_("Whether this token has been used to claim an installation")
    )
    claimed_at = models.DateTimeField(
        _("Claimed At"),
        null=True,
        blank=True,
        help_text=_("When this token was claimed")
    )
    claimed_by_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='claimed_tokens',
        help_text=_("The user who claimed this token")
    )

    class Meta:
        ordering = ['-created_at']
        verbose_name = _("Client Claim Token")
        verbose_name_plural = _("Client Claim Tokens")
        indexes = [
            models.Index(fields=['token']),
            models.Index(fields=['claimed', 'expires_at']),
        ]

    def __str__(self):
        status = "Claimed" if self.claimed else "Active"
        return f"Claim Token for ISR #{self.installation_system_record_id} ({status})"

    def is_valid(self):
        """Check if token is still valid (not expired and not already claimed)."""
        if self.claimed:
            return False
        if timezone.now() > self.expires_at:
            return False
        return True

    def is_expired(self):
        """Check if token has expired."""
        return timezone.now() > self.expires_at

    def mark_as_claimed(self, user):
        """Mark token as claimed by a specific user."""
        self.claimed = True
        self.claimed_at = timezone.now()
        self.claimed_by_user = user
        self.save()
