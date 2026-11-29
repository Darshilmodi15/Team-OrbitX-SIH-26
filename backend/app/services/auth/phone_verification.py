"""Extensibility seam for future SMS or WhatsApp phone OTP verification.

SMS OTP is intentionally not enabled yet (Indian transactional SMS requires DLT sender
registration; WhatsApp OTP requires WhatsApp Business API onboarding). Keeping a clean
provider protocol here allows plugging in SMS or WhatsApp verification later without
changing user schema or auth routes.
"""
from dataclasses import dataclass
import os
from typing import Optional, Protocol

from app.core.brand import APP_NAME
from app.services.sms import get_sms_transport, is_sms_configured


@dataclass(frozen=True)
class PhoneOTPDelivery:
    status: str  # "sent" | "not_configured" | "failed"
    channel: str  # "sms" | "whatsapp" | "none"
    provider_reference: Optional[str] = None
    reason: Optional[str] = None


class PhoneVerificationChannel(Protocol):
    channel_name: str

    def is_configured(self) -> bool: ...

    def send_otp(self, phone_e164: str, code: str, expiry_minutes: int = 10) -> PhoneOTPDelivery: ...


class SMSPhoneVerificationChannel:
    """Future DLT-registered SMS OTP channel backed by app.services.sms transports."""

    channel_name = "sms"

    def is_configured(self) -> bool:
        return is_sms_configured() and os.getenv("ENABLE_PHONE_OTP", "false").strip().lower() == "true"

    def send_otp(self, phone_e164: str, code: str, expiry_minutes: int = 10) -> PhoneOTPDelivery:
        if not self.is_configured():
            return PhoneOTPDelivery(
                status="not_configured",
                channel=self.channel_name,
                reason="Phone SMS OTP verification is not enabled yet.",
            )
        delivery = get_sms_transport().send(
            phone_e164,
            f"{APP_NAME} verification code (valid {expiry_minutes} min): {code}",
        )
        return PhoneOTPDelivery(
            status="sent" if delivery.status == "sent" else "failed",
            channel=self.channel_name,
            provider_reference=delivery.provider_reference,
            reason=delivery.reason,
        )


class WhatsAppPhoneVerificationChannel:
    """Future WhatsApp Business API OTP channel placeholder."""

    channel_name = "whatsapp"

    def is_configured(self) -> bool:
        return bool(
            os.getenv("WHATSAPP_OTP_API_TOKEN", "").strip()
            and os.getenv("WHATSAPP_PHONE_NUMBER_ID", "").strip()
            and os.getenv("ENABLE_PHONE_OTP", "false").strip().lower() == "true"
        )

    def send_otp(self, phone_e164: str, code: str, expiry_minutes: int = 10) -> PhoneOTPDelivery:
        return PhoneOTPDelivery(
            status="not_configured",
            channel=self.channel_name,
            reason="WhatsApp OTP verification is not enabled yet.",
        )


class PhoneVerificationService:
    """Coordinator for optional future phone verification channels (disabled by default)."""

    def __init__(self, channels: Optional[list[PhoneVerificationChannel]] = None):
        self._channels: list[PhoneVerificationChannel] = channels or [
            SMSPhoneVerificationChannel(),
            WhatsAppPhoneVerificationChannel(),
        ]

    def active_channel(self) -> Optional[PhoneVerificationChannel]:
        for channel in self._channels:
            if channel.is_configured():
                return channel
        return None

    def is_enabled(self) -> bool:
        return self.active_channel() is not None

    def send_verification_code(
        self,
        phone_e164: str,
        code: str,
        expiry_minutes: int = 10,
    ) -> PhoneOTPDelivery:
        channel = self.active_channel()
        if channel is None:
            return PhoneOTPDelivery(
                status="not_configured",
                channel="none",
                reason="Phone verification is not enabled yet; phone_verified remains false.",
            )
        return channel.send_otp(phone_e164, code, expiry_minutes=expiry_minutes)


phone_verification_service = PhoneVerificationService()
