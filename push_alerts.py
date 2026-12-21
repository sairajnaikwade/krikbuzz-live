"""Opt-in Web Push. Private subscription material never enters public events."""

import base64
import json
import logging
import os
from urllib.parse import urlsplit

import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from py_vapid import Vapid
from pywebpush import WebPushException, webpush
from pydantic import BaseModel, Field, field_validator


def encode(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode(raw):
    return base64.b64decode(raw + "=" * (-len(raw) % 4), altchars=b"-_", validate=True)


def public_key():
    private = os.getenv("PUSH_PRIVATE_KEY")
    subject = os.getenv("PUSH_SUBJECT", "")
    if not private or not subject.startswith(("mailto:", "https://")):
        return None
    try:
        key = Vapid.from_string(private).public_key
        return encode(
            key.public_bytes(
                serialization.Encoding.X962,
                serialization.PublicFormat.UncompressedPoint,
            )
        )
    except (ValueError, TypeError):
        return None


def make_key():
    value = ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value
    return encode(value.to_bytes(32, "big"))


def trusted_endpoint(endpoint):
    """Accept only HTTPS browser push services; never follow redirects."""
    try:
        if any(c.isspace() or ord(c) > 127 for c in endpoint):
            return False
        url = urlsplit(endpoint)
        host = url.hostname or ""
        return (
            url.scheme == "https"
            and url.port in (443, None)
            and not url.username
            and not url.password
            and not url.fragment
            and bool(url.path and url.path != "/")
            and (
                host
                in {
                    "fcm.googleapis.com",
                    "updates.push.services.mozilla.com",
                    "web.push.apple.com",
                }
                or host.endswith(".notify.windows.com")
            )
        )
    except ValueError:
        return False


class Keys(BaseModel):
    p256dh: str = Field(min_length=80, max_length=100)
    auth: str = Field(min_length=20, max_length=30)

    @field_validator("p256dh")
    @classmethod
    def public_point(cls, value):
        raw = decode(value)
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw)
        if len(raw) != 65:
            raise ValueError("Expected uncompressed public key")
        return value

    @field_validator("auth")
    @classmethod
    def auth_secret(cls, value):
        if len(decode(value)) != 16:
            raise ValueError("Expected 16-byte secret")
        return value


class Subscription(BaseModel):
    endpoint: str = Field(max_length=2048)
    keys: Keys

    @field_validator("endpoint")
    @classmethod
    def endpoint_address(cls, value):
        if not trusted_endpoint(value):
            raise ValueError("Unsupported browser push service")
        return value


class NoRedirectSession(requests.Session):
    def request(self, method, url, **kwargs):
        kwargs["allow_redirects"] = False
        return super().request(method, url, **kwargs)


def send(subscription, payload):
    """Executed in a worker thread. Return True only for expired endpoints."""
    if not trusted_endpoint(subscription["endpoint"]):
        return True
    try:
        with NoRedirectSession() as session:
            session.trust_env = False
            webpush(
                subscription_info=subscription,
                data=json.dumps(payload),
                vapid_private_key=Vapid.from_string(os.environ["PUSH_PRIVATE_KEY"]),
                vapid_claims={"sub": os.environ["PUSH_SUBJECT"]},
                ttl=45,
                timeout=5,
                requests_session=session,
            )
        logging.getLogger("uvicorn.error").info(
            "Wicket push accepted (seq=%s)", payload["seq"]
        )
        return False
    except WebPushException as exc:
        status = exc.response.status_code if exc.response is not None else None
        logging.warning("Wicket push failed: HTTP %s", status)
        return status in (404, 410)
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        logging.warning("Wicket push failed: %s", type(exc).__name__)
        return False
