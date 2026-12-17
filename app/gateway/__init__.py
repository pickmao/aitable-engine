"""Authentication, authorization, and policy boundary for capabilities."""

from app.gateway.errors import CapabilityAccessDenied
from app.gateway.session import CapabilityGateway

__all__ = ["CapabilityAccessDenied", "CapabilityGateway"]
