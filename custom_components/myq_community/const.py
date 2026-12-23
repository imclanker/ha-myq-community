"""Constants for the myQ Community integration."""

DOMAIN = "myq_community"

CONF_EMAIL = "email"
CONF_PASSWORD = "password"
CONF_SCAN_INTERVAL = "scan_interval"

DEFAULT_SCAN_INTERVAL = 120  # seconds

MIN_SCAN_INTERVAL = 30
MAX_SCAN_INTERVAL = 3600

ATTR_COMMUNITY = "community"
ATTR_SERIAL = "serial_number"
ATTR_DEVICE_TYPE = "device_type"
ATTR_DEVICE_FAMILY = "device_family"



# Event fired on the HA event bus for every newly observed access event.
EVENT_MYQ_ACCESS = f"{DOMAIN}_access"

# Service returning the access history (like the app's History screen).
SERVICE_GET_HISTORY = "get_history"

# Guest-pass services.
SERVICE_CREATE_GUEST_PASS = "create_guest_pass"
SERVICE_DELETE_GUEST_PASS = "delete_guest_pass"
