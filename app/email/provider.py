"""Email provider abstraction."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime

from app.email.models import RawEmail


class EmailProvider(ABC):
    """Abstract interface for email data sources."""

    @abstractmethod
    def connect(self) -> None:
        """Establish connection to the email source."""

    @abstractmethod
    def disconnect(self) -> None:
        """Release connection to the email source."""

    @abstractmethod
    def fetch_emails(
        self,
        mailbox: str,
        folder: str,
        since: datetime | None = None,
    ) -> list[RawEmail]:
        """Fetch emails from the specified mailbox and folder."""

    @property
    @abstractmethod
    def is_connected(self) -> bool:
        """Return whether the provider is currently connected."""
