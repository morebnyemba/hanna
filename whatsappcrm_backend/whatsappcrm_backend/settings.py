# whatsappcrm_backend/whatsappcrm_backend/settings.py

import os
import socket
from pathlib import Path
from datetime import timedelta
import dotenv # For loading .env file
from celery.schedules import crontab

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# --- Environment Variables ---
# Load .env file from the project root
dotenv_file = BASE_DIR / '.env'
if os.path.isfile(dotenv_file):
    dotenv.load_dotenv(dotenv_file)

# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/5.1/howto/deployment/checklist/

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = os.getenv('DJANGO_SECRET_KEY', 'django-insecure-fallback-key-for-dev-only-replace-me-in-env') # Ensure this is in your .env

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = os.getenv('DJANGO_DEBUG', 'True') == 'True' # Default to True for dev if not set

# --- Allowed Hosts ---
# Add your backend domain here. For WebSocket connections to work with
# AllowedHostsOriginValidator, you must also include your frontend domain.
ALLOWED_HOSTS_STRING = os.getenv(
    'DJANGO_ALLOWED_HOSTS',
    'localhost,127.0.0.1,backend.hanna.co.zw,dashboard.hanna.co.zw,hanna.co.zw'
)
ALLOWED_HOSTS = [host.strip() for host in ALLOWED_HOSTS_STRING.split(',') if host.strip()]

# --- CSRF Trusted Origins ---
# Add your frontend domains that will make state-changing requests (POST, PUT, etc.).
# This is crucial for your React frontend to be able to log in and submit data.
CSRF_TRUSTED_ORIGINS_STRING = os.getenv(
    'CSRF_TRUSTED_ORIGINS',
    'http://localhost:5173,http://127.0.0.1:5173,https://dashboard.hanna.co.zw,http://dashboard.hanna.co.zw,https://backend.hanna.co.zw,http://backend.hanna.co.zw,https://hanna.co.zw'
)
CSRF_TRUSTED_ORIGINS = [origin.strip() for origin in CSRF_TRUSTED_ORIGINS_STRING.split(',') if origin.strip()]


# Application definition
INSTALLED_APPS = [
    'channels', # Channels must be listed first
    'jazzmin', # Jazzmin must be before django.contrib.admin
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # Third-party apps
    'rest_framework',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist', 
    'csp', # For Content Security Policy
    'corsheaders',
    'django_celery_results',
    'django_celery_beat',
    'media_manager.apps.MediaManagerConfig',
    'django_extensions', # Useful for development, optional
    'drf_spectacular', # For OpenAPI schema generation
    'django_prometheus', # For metrics collection

    # Our apps
    'admin_api',  # Centralized Admin API for frontend
    'users',
    'integrations.apps.IntegrationsConfig',  # Third-party integrations (Zoho, etc.)
    "paynow_integration.apps.PaynowIntegrationConfig",
    "stats",
    'meta_integration.apps.MetaIntegrationConfig',
    'conversations.apps.ConversationsConfig',
    'flows.apps.FlowsConfig',
    'products_and_services.apps.ProductsAndServicesConfig',
    'notifications.apps.NotificationsConfig',
    'customer_data.apps.CustomerDataConfig',
    'ai_integration.apps.AiIntegrationConfig',
    'analytics.apps.AnalyticsConfig',
    'email_integration.apps.EmailIntegrationConfig',
    'warranty.apps.WarrantyConfig',
    'installation_systems.apps.InstallationSystemsConfig',
    'solar_integration.apps.SolarIntegrationConfig',  # Solar system monitoring (Deye, etc.)
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware', # WhiteNoise middleware
    'django.contrib.sessions.middleware.SessionMiddleware', 
    'corsheaders.middleware.CorsMiddleware', # Should be placed high
    'csp.middleware.CSPMiddleware', # Should be placed after security/cors middleware
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware', 
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'whatsappcrm_backend.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'], # Optional project-level templates
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'whatsappcrm_backend.wsgi.application'
ASGI_APPLICATION = 'whatsappcrm_backend.asgi.application' # Crucial for Django Channels


# Database
DB_ENGINE_DEFAULT = 'django.db.backends.postgresql'
DB_NAME_DEFAULT = 'whatsapp_crm_dev'  # The database name you created
DB_USER_DEFAULT = 'crm_user'          # The user you created
DB_PASSWORD_DEFAULT = ''                # It's best to set this in your .env file
DB_HOST_DEFAULT = 'localhost'           # Or '127.0.0.1'
DB_PORT_DEFAULT = '5432'                # Default PostgreSQL port

DATABASES = {
    'default': {
        'ENGINE': os.getenv('DB_ENGINE', DB_ENGINE_DEFAULT),
        'NAME': os.getenv('DB_NAME', DB_NAME_DEFAULT),
        'USER': os.getenv('DB_USER', DB_USER_DEFAULT),
        'PASSWORD': os.getenv('DB_PASSWORD', DB_PASSWORD_DEFAULT), # Ensure this is in your .env!
        'HOST': os.getenv('DB_HOST', DB_HOST_DEFAULT),
        'PORT': os.getenv('DB_PORT', DB_PORT_DEFAULT),
        # Connection pooling: Keep database connections open for reuse instead of
        # opening/closing a new connection for every request or Celery task.
        # This significantly reduces latency, especially for high-concurrency workers.
        # 0 closes the connection at the end of each request/task; a number of
        # seconds keeps it open that long (None, which this setting cannot express,
        # would mean unlimited).
        #
        # Only safe above 0 where connections can actually be reused -- long-lived
        # threads or processes. The gevent Celery workers override this to 0 via
        # DB_CONN_MAX_AGE in docker-compose.yml: they get a fresh greenlet (and so
        # a fresh thread-local connection) per task, so a persistent connection is
        # never reused, just leaked until it ages out. See the comment there.
        'CONN_MAX_AGE': int(os.getenv('DB_CONN_MAX_AGE', '600')),  # 10 minutes
        # Health checks: Verify connections are still usable before reusing them.
        # Prevents errors from stale/broken connections after server restarts or timeouts.
        'CONN_HEALTH_CHECKS': True,
    }
}

# Backstop: have Postgres end any session that sits idle inside an open
# transaction. Nothing here legitimately does, and one that does holds its row
# locks until it ends -- a frozen worker once kept a transaction open for 22h and
# every webhook, reply and read receipt touching that contact queued behind it.
# Five minutes turns that from an outage into a blip.
if DATABASES['default']['ENGINE'] == 'django.db.backends.postgresql':
    DATABASES['default']['OPTIONS'] = {
        'options': '-c idle_in_transaction_session_timeout={}'.format(
            int(os.getenv('DB_IDLE_IN_TRANSACTION_TIMEOUT_MS', '300000'))
        ),
    }

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Internationalization
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Africa/Harare' 
USE_I18N = True
USE_TZ = True 

# Static files
# Static files
STATIC_URL = '/static/' 
STATIC_ROOT = BASE_DIR / 'staticfiles' # For production `collectstatic`

# Media files (user-uploaded content)
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'mediafiles' # Path where user-uploaded files will be stored.

# --- Session Configuration ---
# Configure session cookies for cross-origin requests
SESSION_COOKIE_SAMESITE = 'None'  # Allow cross-origin cookies
SESSION_COOKIE_SECURE = not DEBUG  # Require HTTPS in production
SESSION_COOKIE_HTTPONLY = True  # Prevent JavaScript access
SESSION_COOKIE_NAME = 'sessionid'
SESSION_ENGINE = 'django.contrib.sessions.backends.db'  # Database-backed sessions

# CSRF Cookie Configuration
CSRF_COOKIE_SAMESITE = 'None'
CSRF_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_HTTPONLY = False  # Allow JavaScript to read (needed for axios)

# --- Email Settings ---
# For sending emails (e.g., confirmations, notifications).
# These should be configured in your .env file for production.
EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
EMAIL_HOST = os.getenv('EMAIL_HOST', 'mail.hanna.co.zw')
EMAIL_PORT = int(os.getenv('EMAIL_PORT', 587))
EMAIL_USE_TLS = os.getenv('EMAIL_USE_TLS', 'True') == 'True'
EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '')

DEFAULT_FROM_EMAIL = os.getenv('DEFAULT_FROM_EMAIL', 'installations@hanna.co.zw')



# Default primary key field type
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# --- Django REST Framework Settings ---
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
        'rest_framework.authentication.SessionAuthentication', # For browsable API & Django Admin
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated', # Default to requiring authentication
    ),
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 20,
    'DEFAULT_THROTTLE_RATES': {
        # Limits abuse of the unauthenticated Paynow payment-initiation endpoint
        # (each call triggers a real USSD/mobile-money push to a phone number).
        'payment_initiation': '10/hour',
        # Online shop (per client IP)
        'shop_checkout': os.getenv('SHOP_CHECKOUT_RATE', '30/hour'),
        'shop_order_status': os.getenv('SHOP_ORDER_STATUS_RATE', '1200/hour'),
        'shop_search': os.getenv('SHOP_SEARCH_RATE', '3000/hour'),
    },
}

# --- Simple JWT Settings ---
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=int(os.getenv('JWT_ACCESS_TOKEN_LIFETIME_MINUTES', '60'))),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=int(os.getenv('JWT_REFRESH_TOKEN_LIFETIME_DAYS', '7'))),
    'ROTATE_REFRESH_TOKENS': os.getenv('JWT_ROTATE_REFRESH_TOKENS', 'True') == 'True',
    'BLACKLIST_AFTER_ROTATION': os.getenv('JWT_BLACKLIST_AFTER_ROTATION', 'True') == 'True',
    'UPDATE_LAST_LOGIN': os.getenv('JWT_UPDATE_LAST_LOGIN', 'False') == 'True',
    'ALGORITHM': 'HS256',
    'SIGNING_KEY': SECRET_KEY, 
    'VERIFYING_KEY': None, 
    'AUDIENCE': None, 'ISSUER': None, 'JWK_URL': None, 'LEEWAY': timedelta(seconds=0),
    'AUTH_HEADER_TYPES': ('Bearer',), 
    'AUTH_HEADER_NAME': 'HTTP_AUTHORIZATION',
    'USER_ID_FIELD': 'id', 'USER_ID_CLAIM': 'user_id',
    'USER_AUTHENTICATION_RULE': 'rest_framework_simplejwt.authentication.default_user_authentication_rule',
    'AUTH_TOKEN_CLASSES': ('rest_framework_simplejwt.tokens.AccessToken',),
    'TOKEN_TYPE_CLAIM': 'token_type', 'JTI_CLAIM': 'jti',
    'SLIDING_TOKEN_REFRESH_EXP_CLAIM': 'refresh_exp',
    'SLIDING_TOKEN_LIFETIME': timedelta(minutes=int(os.getenv('JWT_SLIDING_TOKEN_LIFETIME_MINUTES', '5'))),
    'SLIDING_TOKEN_REFRESH_LIFETIME': timedelta(days=int(os.getenv('JWT_SLIDING_TOKEN_REFRESH_LIFETIME_DAYS', '1'))),
}

# --- CORS Settings ---
# This tells the browser that it's safe to accept cross-origin requests from your frontend.
CORS_ALLOWED_ORIGINS_STRING = os.getenv(
    'CORS_ALLOWED_ORIGINS',
    'http://localhost:5173,http://127.0.0.1:5173,https://dashboard.hanna.co.zw,http://dashboard.hanna.co.zw,https://hanna.co.zw'
)
CORS_ALLOWED_ORIGINS = [origin.strip() for origin in CORS_ALLOWED_ORIGINS_STRING.split(',') if origin.strip()]
CORS_ALLOW_CREDENTIALS = True

# Explicitly define allowed methods for CORS
CORS_ALLOW_METHODS = [
    'DELETE',
    'GET',
    'OPTIONS',
    'PATCH',
    'POST',
    'PUT',
]

# Explicitly define allowed headers for CORS
CORS_ALLOW_HEADERS = [
    'accept',
    'accept-encoding',
    'authorization',
    'content-type',
    'dnt',
    'origin',
    'user-agent',
    'x-csrftoken',
    'x-requested-with',
    # Temporary compatibility header to tolerate old frontend bundles
    'withcredentials',
]

# --- Celery Configuration ---
# Ensure your Redis server is running and accessible at this URL.
# Use Redis password from environment variable for security
REDIS_PASSWORD = os.getenv('REDIS_PASSWORD', '')
REDIS_HOST = os.getenv('REDIS_HOST', 'redis')
REDIS_PORT = os.getenv('REDIS_PORT', '6379')

# Security Warning: Ensure REDIS_PASSWORD is set in production!
if not REDIS_PASSWORD and not DEBUG:
    raise ValueError("REDIS_PASSWORD environment variable must be set in production!")

# Validate REDIS_PORT is a valid integer
try:
    int(REDIS_PORT)
except ValueError:
    raise ValueError(f"REDIS_PORT must be a valid integer, got: {REDIS_PORT}")

# Validate REDIS_PASSWORD doesn't contain special URL chars that could break URL parsing
if REDIS_PASSWORD and ('@' in REDIS_PASSWORD or ':' in REDIS_PASSWORD or '/' in REDIS_PASSWORD):
    import urllib.parse
    REDIS_PASSWORD = urllib.parse.quote(REDIS_PASSWORD, safe='')
    print(f"Warning: REDIS_PASSWORD contains special characters, URL-encoding for Redis URL")

# Build Celery broker URL with password
if REDIS_PASSWORD:
    CELERY_BROKER_URL = os.getenv('CELERY_BROKER_URL', f'redis://:{REDIS_PASSWORD}@{REDIS_HOST}:{REDIS_PORT}/0')
else:
    # Development mode only - no password
    CELERY_BROKER_URL = os.getenv('CELERY_BROKER_URL', f'redis://{REDIS_HOST}:{REDIS_PORT}/0')

CELERY_RESULT_BACKEND = 'django-db' # Use a different DB for results
CELERY_ACCEPT_CONTENT = ['json'] # Content types to accept
CELERY_TASK_SERIALIZER = 'json'  # How tasks are serialized
CELERY_RESULT_SERIALIZER = 'json'# How results are serialized
CELERY_TIMEZONE = TIME_ZONE # Use Django's timezone (should be 'UTC')
CELERY_TASK_TRACK_STARTED = True # Optional: To track if a task has started
# Global ceiling, deliberately generous: it is the backstop for the long CPU/AI
# tasks on the prefork cpu_heavy worker (media sync, Gemini attachment
# processing, solar sync), whose realistic upper bound is not well characterised.
# Latency-sensitive tasks do NOT rely on it -- they set their own much tighter
# time_limit/soft_time_limit in their @shared_task decorators, because 30 minutes
# is far too long to let one wedged task hold a slot on the messaging or flow
# worker (see meta_integration/tasks.py and flows/tasks.py).
#
# Note which limit actually bites on which worker. The messaging and flow workers
# run the gevent pool, and celery.concurrency.gevent's TaskPool.on_apply accepts
# only `timeout` (the HARD limit, enforced with gevent.Timeout) -- `soft_timeout`
# is passed by the worker but swallowed into **_ and never applied. So on those
# two workers the hard limit is the one that does anything; the soft limits below
# matter on the prefork cpu_heavy worker, where both are honoured.
CELERY_TASK_TIME_LIMIT = int(os.getenv('CELERY_TASK_TIME_LIMIT_SECONDS', '1800'))
# Soft limit raises SoftTimeLimitExceeded inside the task so it can clean up
# before the hard kill. Prefork only, per the note above.
CELERY_TASK_SOFT_TIME_LIMIT = int(os.getenv('CELERY_TASK_SOFT_TIME_LIMIT_SECONDS', '1680'))
CELERY_RESULT_EXTENDED = True
CELERY_CACHE_BACKEND = 'django-cache'

# --- Celery Task Queues and Routing ---
# Define queues for different types of workloads.
# The 'whatsapp' queue is dedicated to time-sensitive WhatsApp message tasks
# to prevent them from being delayed by other I/O-bound or periodic tasks.
from kombu import Queue
CELERY_TASK_DEFAULT_QUEUE = 'celery'

# IMPORTANT: These queue names must stay in sync with the worker `-Q` lists in
# docker-compose.yml:
#   • messaging worker -> whatsapp, msg_sending, celery
#   • flow worker      -> flow_processing
#   • cpu worker       -> cpu_heavy
# A task routed to a queue that no running worker consumes will never execute
# (the bot silently stops responding), so every queue used in CELERY_TASK_ROUTES
# or a task's `queue=` decorator MUST be declared here AND consumed by a worker.
CELERY_TASK_QUEUES = (
    Queue('celery', routing_key='celery'),                  # Default / general I/O-bound tasks
    Queue('whatsapp', routing_key='whatsapp'),              # Inbound WhatsApp handling (e.g. media download)
    Queue('msg_sending', routing_key='msg_sending'),        # Outgoing message dispatch + read receipts
    Queue('flow_processing', routing_key='flow_processing'),# Flow engine: turns inbound messages into replies
    Queue('cpu_heavy', routing_key='cpu_heavy'),            # CPU/latency-heavy work (AI, media sync)
)

# Auto-create queues that aren't pre-declared, so a stray queue name never causes
# tasks to be silently dropped.
CELERY_TASK_CREATE_MISSING_QUEUES = True

# Route tasks to the queue consumed by their dedicated worker so the workload is
# spread across all three workers instead of piling onto one.
#
# Note: `task_routes` takes precedence over a task's `queue=` decorator in Celery,
# so these entries are also kept consistent with the decorators to avoid surprises.
# Previously every WhatsApp task was routed to a single 'whatsapp' queue, which
# left the dedicated flow/cpu workers idle and made the messaging worker a
# bottleneck (slow blocking AI calls starved message delivery and flow replies).
CELERY_TASK_ROUTES = {
    # --- Outgoing message dispatch + read receipts -> messaging worker ---
    'meta_integration.tasks.send_whatsapp_message_task': {'queue': 'msg_sending'},
    'meta_integration.tasks.send_read_receipt_task': {'queue': 'msg_sending'},
    # --- Inbound media download -> messaging worker (whatsapp) ---
    'meta_integration.download_whatsapp_media_task': {'queue': 'whatsapp'},
    # --- Flow engine (generates the reply) -> dedicated flow worker ---
    'flows.tasks.process_flow_for_message_task': {'queue': 'flow_processing'},
    # --- Gemini AI work -> flow worker (gevent, I/O-bound: greenlets yield while
    #     waiting on the model, giving far more concurrency than the prefork
    #     cpu_heavy pool). Kept off the messaging worker so slow AI calls never
    #     block outgoing message delivery. ---
    'flows.handle_ai_conversation_task': {'queue': 'flow_processing'},
    'flows.handle_ai_shopping_task': {'queue': 'flow_processing'},
    # --- Other CPU-intensive tasks ---
    'media_manager.tasks.trigger_media_asset_sync_task': {'queue': 'cpu_heavy'},
    'email_integration.process_attachment_with_gemini': {'queue': 'cpu_heavy'},
}

# --- Celery Worker Optimization ---
# Prefetch multiplier: number of tasks a worker prefetches. Lower values
# reduce latency for high-priority tasks by avoiding large prefetch buffers.
CELERY_WORKER_PREFETCH_MULTIPLIER = int(os.getenv('CELERY_WORKER_PREFETCH_MULTIPLIER', '1'))

# Late ack: acknowledge tasks after execution (not before). This prevents
# task loss if a worker crashes mid-execution.
CELERY_TASK_ACKS_LATE = True

# Reject tasks on worker lost (requeue them to be picked up by another worker)
CELERY_TASK_REJECT_ON_WORKER_LOST = True

# Keep broker connections resilient AND bounded. Kombu's redis transport
# defaults socket_timeout/socket_connect_timeout to None (Kombu source,
# kombu/transport/redis.py) -- meaning a producer call (.delay()/apply_async(),
# e.g. the one in stats/signals.py's on_contact_change, which fires
# synchronously inside every Contact.save(), including from request handlers)
# can block that thread forever if the connection is bad. Plain
# socket_keepalive=True alone does not fix this: without tuned intervals it
# just uses the OS defaults (Linux waits ~2 hours of idle time before even
# starting keepalive probes), so a half-open connection goes undetected for
# a very long time. Both must be set explicitly so a wedged connection fails
# fast with a catchable error instead of hanging the request that touched it.
# (Note: AMQP broker_heartbeat does NOT apply to the Redis transport, so the
# "missed heartbeat" gossip lines are handled at the worker level instead —
# the workers run with --without-gossip/--without-mingle/--without-heartbeat
# in docker-compose.yml, since those inter-worker clustering features are
# RabbitMQ-oriented and only add overhead/noise on a single-broker Redis setup.)
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_BROKER_TRANSPORT_OPTIONS = {
    'socket_timeout': 5,          # Max seconds to wait on a send/recv before giving up.
    'socket_connect_timeout': 5,  # Max seconds to wait when establishing a new connection.
    'socket_keepalive': True,
    'socket_keepalive_options': {
        socket.TCP_KEEPIDLE: 60,   # Start probing after 60s idle (Linux default is 7200s).
        socket.TCP_KEEPINTVL: 10,  # Probe every 10s thereafter.
        socket.TCP_KEEPCNT: 3,     # Give up (and let socket_timeout above catch it) after 3 misses.
    },
}


# --- Channels (WebSocket) Configuration ---
# For development, you can use the in-memory backend.
# For production, Redis is strongly recommended.
CHANNEL_LAYERS = {
    "default": {
        # Use Redis in production for a robust, scalable channel layer
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {
            # In a Docker environment, 'localhost' refers to the container itself.
            # You must use the service name of the Redis container (e.g., 'redis') and password
            # as defined in your docker-compose.yml file.
            # Build Redis URL with password from environment variable
            "hosts": [
                os.getenv('REDIS_URL', f'redis://:{REDIS_PASSWORD}@{REDIS_HOST}:{REDIS_PORT}/1') if REDIS_PASSWORD
                else f'redis://{REDIS_HOST}:{REDIS_PORT}/1'
            ],
        },
        # Use in-memory for local development if you don't have Redis running
        # "BACKEND": "channels.layers.InMemoryChannelLayer"
    },
}

# For Celery Beat (scheduled tasks)
CELERY_BEAT_SCHEDULER = 'django_celery_beat.schedulers:DatabaseScheduler'
# Celery Beat schedule can be configured here. It is currently empty.
CELERY_BEAT_SCHEDULE = {
    # NOTE: do NOT add a celery.backend_cleanup entry here. django_celery_beat's
    # DatabaseScheduler.setup_schedule() calls install_default_entries() before
    # loading this dict, and that installs 'celery.backend_cleanup' at 04:00
    # whenever result_expires is truthy -- which it is (Celery's 1-day default).
    # Expired django-celery-results rows are therefore already being deleted
    # daily. Adding an entry under any *other* key creates a second periodic task
    # pointing at the same job, so the cleanup runs twice a day for no benefit.
    'check-24h-window-reminders': {
        'task': 'notifications.tasks.check_and_send_24h_window_reminders',
        # Runs every hour at the top of the hour.
        'schedule': crontab(minute=0, hour='*'),
    },
    'release-expired-shop-reservations': {
        'task': 'products_and_services.release_expired_shop_reservations',
        # Unpaid web-shop orders give their stock back once the hold expires.
        'schedule': crontab(minute='*/5'),
    },
    'cleanup-idle-conversations': {
        'task': 'flows.cleanup_idle_conversations_task',
        # Runs every 5 minutes to check for idle sessions.
        'schedule': crontab(minute='*/5'),
    },
    'monitor-sla-compliance': {
        'task': 'warranty.tasks.monitor_sla_compliance',
        # Runs every hour at the top of the hour to check SLA status.
        'schedule': crontab(minute=0, hour='*'),
    },
    # Solar Integration Tasks
    'solar-sync-all-credentials': {
        'task': 'solar_integration.sync_all_credentials',
        # Sync solar inverter data every 5 minutes for near real-time data
        'schedule': crontab(minute='*/5'),
    },
    'solar-check-alerts': {
        'task': 'solar_integration.check_alerts',
        # Check for alert conditions every 10 minutes (after sync)
        'schedule': crontab(minute='*/10'),
    },
    'solar-aggregate-daily-stats': {
        'task': 'solar_integration.aggregate_daily_stats',
        # Aggregate daily stats at 1 AM every day
        'schedule': crontab(minute=0, hour=1),
    },
    'solar-send-alert-notifications': {
        'task': 'solar_integration.send_alert_notifications',
        # Send alert notifications every minute
        'schedule': crontab(minute='*'),
    },
    'solar-cleanup-old-data-points': {
        'task': 'solar_integration.cleanup_old_data_points',
        # Clean up old data points weekly on Sunday at 3 AM
        'schedule': crontab(minute=0, hour=3, day_of_week=0),
    },
    # 'fetch-mailu-attachments-periodically': {
    #     'task': 'email_integration.fetch_email_attachments_task',
    #     'schedule': 5.0,  # This is now replaced by the idle_email_fetcher service
    # },
}

# --- Application-Specific Settings ---
CONVERSATION_EXPIRY_DAYS = int(os.getenv('CONVERSATION_EXPIRY_DAYS', '60'))
ADMIN_WHATSAPP_NUMBER = os.getenv('ADMIN_WHATSAPP_NUMBER', None) # e.g., '15551234567'
ADMIN_NOTIFICATION_FALLBACK_TEMPLATE_NAME = os.getenv('ADMIN_NOTIFICATION_FALLBACK_TEMPLATE_NAME', 'admin_notification_alert')
# Frontend Dashboard URL for admin redirects (configurable across environments)
FRONTEND_DASHBOARD_URL = os.getenv('FRONTEND_DASHBOARD_URL', 'https://dashboard.hanna.co.zw')


# --- Logging Configuration ---
LOGGING = {
    'version': 1, 'disable_existing_loggers': False,
    'formatters': {
        'verbose': {'format': '{levelname} {asctime} {module} {process:d} {thread:d} {message}', 'style': '{'},
        'simple': {'format': '[{asctime}] {levelname} {module} {message}', 'style': '{', 'datefmt': '%Y-%m-%d %H:%M:%S'},
    },
    'handlers': {'console': {'class': 'logging.StreamHandler', 'formatter': 'simple'}},
    'root': {'handlers': ['console'], 'level': 'INFO'},
    'loggers': {
        'django': {'handlers': ['console'], 'level': os.getenv('DJANGO_LOG_LEVEL', 'INFO'), 'propagate': False},
        'django.request': {'handlers': ['console'], 'level': 'ERROR', 'propagate': False},
        'celery': {'handlers': ['console'], 'level': 'INFO', 'propagate': True},
        'meta_integration': {'handlers': ['console'], 'level': 'DEBUG', 'propagate': False},
        'conversations': {'handlers': ['console'], 'level': 'DEBUG', 'propagate': False},
        'flows': {'handlers': ['console'], 'level': 'DEBUG', 'propagate': False},
        'customer_data': {'handlers': ['console'], 'level': 'DEBUG', 'propagate': False},
    },
}

WHATSAPP_APP_SECRET = os.getenv('WHATSAPP_APP_SECRET', None)
# --- Jazzmin Admin Theme Settings ---
JAZZMIN_SETTINGS = {
    "site_title": "Hanna",
    "site_header": os.getenv('SITE_HEADER', 'Hanna by Pfungwa'),
    "site_brand": "A-W",
    "site_logo_classes": "img-circle",
    # Path to logo, relative to static files.
    # It should not include /static/ in the path.
    "site_logo": "admin/img/hanna_logo.png",
    "welcome_sign": "Welcome to Hanna by Pfungwa Admin",
    "copyright": "Slyker Tech Web Services and Patners.",
    "search_model": ["auth.User", "meta_integration.MetaAppConfig", "conversations.Contact", "flows.Flow"],
    "user_avatar": None,
    "topmenu_links": [
        {"name": "Home", "url": "admin:index", "permissions": ["auth.view_user"]},
        {"model": "auth.User"},
        {"name": "Sync Zoho", "url": "/crm-api/products/admin/sync-zoho/", "permissions": ["auth.view_user"], "icon": "fas fa-sync"},
    ],
    "show_sidebar": True,
    "navigation_expanded": True,
    "hide_apps": [],
    "hide_models": [],
    "icons": {
        "auth": "fas fa-users-cog", "auth.user": "fas fa-user", "auth.Group": "fas fa-users",
        "integrations": "fas fa-plug",
        "integrations.ZohoCredential": "fas fa-key",
        "meta_integration": "fab fa-whatsapp-square",
        "meta_integration.MetaAppConfig": "fas fa-cogs", "meta_integration.WebhookEventLog": "fas fa-history",
        "conversations": "fas fa-comments",
        "conversations.Contact": "fas fa-address-book", "conversations.Message": "fas fa-envelope",
        "flows": "fas fa-project-diagram",
        "flows.Flow": "fas fa-bezier-curve", "flows.FlowStep": "fas fa-shoe-prints",
        "flows.FlowTransition": "fas fa-route", "flows.ContactFlowState": "fas fa-map-signs",
        "customer_data": "fas fa-users-cog",
        "customer_data.CustomerProfile": "fas fa-user-tie",
        "customer_data.Interaction": "fas fa-handshake",
        "customer_data.Order": "fas fa-shopping-cart", "customer_data.OrderItem": "fas fa-box-open",
        "customer_data.InstallationRequest": "fas fa-tools", "customer_data.SiteAssessmentRequest": "fas fa-clipboard-list",
        "customer_data.Payment": "fas fa-credit-card",
        "solar_integration": "fas fa-solar-panel",
        "solar_integration.SolarInverterBrand": "fas fa-building",
        "solar_integration.SolarAPICredential": "fas fa-key",
        "solar_integration.SolarStation": "fas fa-industry",
        "solar_integration.SolarInverter": "fas fa-bolt",
        "solar_integration.SolarAlert": "fas fa-exclamation-triangle",
    },
    "default_icon_parents": "fas fa-chevron-circle-right",
    "default_icon_children": "fas fa-circle",
    "related_modal_active": False,
    "show_ui_builder": False, # Set to True in dev to customize Jazzmin theme via UI
    "changeform_format": "horizontal_tabs",
}

JAZZMIN_UI_TWEAKS = {
    "navbar_small_text": False, "footer_small_text": False, "body_small_text": False,
    "brand_small_text": False, "brand_colour": "navbar-success", "accent": "accent-teal",
    "navbar": "navbar-dark navbar-success", "no_navbar_border": False, "navbar_fixed": True,
    "layout_boxed": False, "footer_fixed": False, "sidebar_fixed": True,
    "sidebar": "sidebar-dark-success", "sidebar_nav_small_text": False,
    "sidebar_disable_expand": False, "sidebar_nav_child_indent": False,
    "sidebar_nav_compact_style": False, "sidebar_nav_flat_style": False,
    "sidebar_nav_legacy_style": False, "sidebar_nav_accordion": True,
    "actions_sticky_top": True
}

# Ensure your .env file has DJANGO_SECRET_KEY and other sensitive variables.
# Example .env content (should be in a separate .env file at project root):
# DJANGO_SECRET_KEY="your-actual-strong-secret-key-here"
# DJANGO_DEBUG="False" # Set to "False" for production
# DJANGO_ALLOWED_HOSTS="autochats.havano.online,crmbackend.lifeinternationalministries.com,localhost,127.0.0.1"
# CSRF_TRUSTED_ORIGINS="https://autochats.havano.online,http://localhost:5173"
# CORS_ALLOWED_ORIGINS="https://autochats.havano.online,http://localhost:5173"
# BACKEND_DOMAIN_FOR_CSP="crmbackend.lifeinternationalministries.com"
# FRONTEND_DOMAIN_FOR_CSP="autochats.havano.online"

# --- Content Security Policy (CSP) ---
# This is to address browser errors blocking API calls from the frontend due to CSP.
# This configuration uses the `django-csp` package, which you will need to install.

# The domain of your backend API that the frontend needs to connect to.
# It's best to set this in your .env file.
BACKEND_DOMAIN_FOR_CSP = os.getenv('BACKEND_DOMAIN_FOR_CSP', 'backend.hanna.co.zw')
FRONTEND_DOMAIN_FOR_CSP = os.getenv('FRONTEND_DOMAIN_FOR_CSP', 'dashboard.hanna.co.zw')

# Public base URL of this backend, used to build absolute callback URLs (e.g. the
# Paynow IPN result_url). Defaults to BACKEND_DOMAIN_FOR_CSP so payment callbacks
# work out of the box without a separately-maintained env var; override with
# SITE_URL if the public-facing domain differs from the CSP backend domain.
SITE_URL = os.getenv('SITE_URL', f'https://{BACKEND_DOMAIN_FOR_CSP}')

# Public storefront, linked from WhatsApp messages (e.g. the bot's shop menu
# falls back to https://hanna.co.zw/shop/appliances when a section has nothing
# in the WhatsApp catalogue yet).
SHOP_PUBLIC_URL = os.getenv('SHOP_PUBLIC_URL', 'https://hanna.co.zw/shop')
# Minutes an unpaid web-shop order holds its stock before it is cancelled.
SHOP_STOCK_HOLD_MINUTES = int(os.getenv('SHOP_STOCK_HOLD_MINUTES', '30'))
# Public base URL for product images in storefront API responses. The Next.js
# server may call the API on an internal hostname, so never derive it from the request.
SHOP_MEDIA_BASE_URL = os.getenv('SHOP_MEDIA_BASE_URL', f"https://{os.getenv('BACKEND_DOMAIN_FOR_CSP', 'backend.hanna.co.zw')}")
# 'shop' cache: Redis (db 2) by default; set SHOP_CACHE_URL=locmem to keep it in-process.
SHOP_CACHE_URL = os.getenv(
    'SHOP_CACHE_URL',
    f'redis://:{REDIS_PASSWORD}@{REDIS_HOST}:{REDIS_PORT}/2' if REDIS_PASSWORD else f'redis://{REDIS_HOST}:{REDIS_PORT}/2',
)
CACHES = {
    'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'},
    'shop': (
        {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'shop'}
        if SHOP_CACHE_URL == 'locmem' else
        {
            'BACKEND': 'django.core.cache.backends.redis.RedisCache',
            'LOCATION': SHOP_CACHE_URL,
            'TIMEOUT': 300,
            'KEY_PREFIX': 'hanna',
            # Fail fast: a slow cache must never make the shop slow.
            'OPTIONS': {'socket_connect_timeout': 0.5, 'socket_timeout': 0.5},
        }
    ),
}
# On-demand revalidation of the Next.js storefront when products change.
# Leave the URL blank to rely on time-based revalidation only.
SHOP_REVALIDATE_URL = os.getenv('SHOP_REVALIDATE_URL', '')  # e.g. https://hanna.co.zw/api/revalidate
SHOP_REVALIDATE_SECRET = os.getenv('SHOP_REVALIDATE_SECRET', '')
# Shared key the Next.js server sends (X-Shop-Server-Key) so server rendering isn't IP-throttled.
SHOP_SERVER_KEY = os.getenv('SHOP_SERVER_KEY', '')
# Cache for public shop listings (seconds). Fails open if the cache is down.
SHOP_LISTING_CACHE_SECONDS = int(os.getenv('SHOP_LISTING_CACHE_SECONDS', '120'))
# Meta Conversions API (server-side purchase events). Both blank = disabled.
META_PIXEL_ID = os.getenv('META_PIXEL_ID', '')
META_CAPI_ACCESS_TOKEN = os.getenv('META_CAPI_ACCESS_TOKEN', '')
META_CAPI_TEST_EVENT_CODE = os.getenv('META_CAPI_TEST_EVENT_CODE', '')

# Meta App ID, needed only to upload a WhatsApp profile photo (Resumable Upload
# API). Optional: if unset, it is looked up from the access token via GET /app.
META_APP_ID = os.getenv('META_APP_ID', '')

# Base directives for production
connect_src_list = [
    "'self'",
    f"https://{BACKEND_DOMAIN_FOR_CSP}",
    f"wss://{BACKEND_DOMAIN_FOR_CSP}",
    f"https://{FRONTEND_DOMAIN_FOR_CSP}",
    f"wss://{FRONTEND_DOMAIN_FOR_CSP}",
]

# Add local development sources if in DEBUG mode
if DEBUG:
    connect_src_list.extend([
        'http://localhost:8000',
        'ws://localhost:8000',
        'http://127.0.0.1:8000',
        'ws://127.0.0.1:8000',
        'http://localhost:5173', # Vite dev server
        'ws://localhost:5173',   # Vite HMR WebSocket
    ])

# New format for django-csp >= 4.0
CONTENT_SECURITY_POLICY = {
    'DIRECTIVES': {
        'default-src': ("'self'",),
        'connect-src': tuple(connect_src_list),
        'script-src': ("'self'", "'unsafe-inline'", "'unsafe-eval'"), # 'unsafe-eval' is needed by some libraries, but be cautious.
        'style-src': ("'self'", "'unsafe-inline'", "https://fonts.googleapis.com"), # Allow Google Fonts stylesheets
        'img-src': ("'self'", "data:", "blob:"),
        'font-src': ("'self'", "https://fonts.gstatic.com"), # Allow font files from Google Fonts
        'object-src': ("'none'",),
        'frame-ancestors': ("'none'",),
    }
}

# Obsolete setting, replaced by user roles and the ORDER_RECEIVER_PHONE_ID logic.
# SUPER_ADMIN_WHATSAPP_ID = os.getenv('SUPER_ADMIN_WHATSAPP_ID', None)
ORDER_RECEIVER_PHONE_ID = os.getenv('ORDER_RECEIVER_PHONE_ID', '837416982780000')

# --- Custom Application Settings ---
INVOICE_PROCESSED_NOTIFICATION_GROUPS = os.getenv('INVOICE_PROCESSED_NOTIFICATION_GROUPS', 'System Admins,Sales Team').split(',')


# --- Google Cloud Document AI Settings ---
GCP_PROJECT_ID = os.getenv('GCP_PROJECT_ID')
GCP_PROCESSOR_LOCATION = os.getenv('GCP_PROCESSOR_LOCATION')
GCP_INVOICE_PROCESSOR_ID = os.getenv('GCP_INVOICE_PROCESSOR_ID')

# --- Meta Sync Version Suffix ---
# Version suffix to append to flow and template names when syncing with Meta
# This helps differentiate new syncs from previously synced items after database resets
# Note: Must use underscores only (no dots/periods) as Meta only allows lowercase letters and underscores
META_SYNC_VERSION_SUFFIX = os.getenv('META_SYNC_VERSION_SUFFIX', 'v1_04')
