"""Stałe integracji SunIntegrator."""

DOMAIN = "sunintegrator"

CONF_SOURCE = "source"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_MAX_FAILURES = "max_failures"

DEFAULT_SCAN_INTERVAL = 30  # sekundy
DEFAULT_MAX_FAILURES = 10  # tyle nieudanych odczytów z rzędu zanim encje -> unavailable
REQUEST_TIMEOUT = 10  # sekundy

CONF_CALC_DAILY = "calc_daily"  # lista adresów falowników z obliczaną produkcją dzienną
