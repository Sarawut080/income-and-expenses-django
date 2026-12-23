"""Development settings."""

from .base import *  # noqa: F403, F401

DEBUG = True
ALLOWED_HOSTS = [
    "localhost",
    "127.0.0.1",
    "0.0.0.0",
    ".trycloudflare.com",
    ".ngrok-free.app",
    ".ngrok-free.dev",
    ".ngrok.app",
]
CSRF_TRUSTED_ORIGINS = [
    "https://*.trycloudflare.com",
    "https://*.ngrok-free.app",
    "https://*.ngrok-free.dev",
    "https://*.ngrok.app",
]

NGROK_DOMAIN = (
    env("NGROK_DOMAIN", default="")  # noqa: F405
    .strip()
    .removeprefix("https://")
    .removeprefix("http://")
    .rstrip("/")
)
if NGROK_DOMAIN:
    if NGROK_DOMAIN not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(NGROK_DOMAIN)
    ngrok_origin = f"https://{NGROK_DOMAIN}"
    if ngrok_origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(ngrok_origin)

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}
