"""Outbound Outlook COM helpers (alerts + thread replies)."""

from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Any, Iterator

logger = logging.getLogger(__name__)


@contextmanager
def _com_initialized() -> Iterator[None]:
    """Initialize COM on the current thread (required for FastAPI worker threads)."""
    try:
        import pythoncom  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "pywin32 is required for Outlook integration. Install with: pip install pywin32"
        ) from exc

    initialized = False
    try:
        pythoncom.CoInitialize()
        initialized = True
    except pythoncom.error as exc:
        hr = exc.args[0] if exc.args else None
        # RPC_E_CHANGED_MODE: this thread is already initialized as a different apartment.
        if hr == -2147417850:
            logger.debug(
                "COM already initialized on this thread with a different apartment model"
            )
        else:
            raise

    try:
        yield
    finally:
        if initialized:
            try:
                pythoncom.CoUninitialize()
            except Exception:
                pass


def send_simple_email(to_address: str, subject: str, body: str) -> None:
    """Send a new Outlook email via Desktop COM (for spend alerts, etc.)."""
    import win32com.client  # type: ignore

    with _com_initialized():
        outlook = win32com.client.Dispatch("Outlook.Application")
        mail = outlook.CreateItem(0)  # olMailItem
        mail.To = to_address
        mail.Subject = subject
        mail.Body = body
        mail.Send()
    logger.info("Outlook send: simple mail to=%s subject=%r", to_address, subject)


def reply_to_entry(
    entry_id: str,
    body: str,
    *,
    store_id: str | None = None,
) -> dict[str, Any]:
    """
    Reply in the original Outlook thread using EntryID.

    Returns a small status dict. Raises on failure.
    """
    import win32com.client  # type: ignore

    with _com_initialized():
        outlook = win32com.client.Dispatch("Outlook.Application")
        namespace = outlook.GetNamespace("MAPI")
        if store_id:
            item = namespace.GetItemFromID(entry_id, store_id)
        else:
            item = namespace.GetItemFromID(entry_id)
        reply = item.Reply()
        # Prepend our notice; keep thread history from Outlook Reply()
        existing = reply.Body or ""
        reply.Body = f"{body.strip()}\n\n{existing}"
        reply.Send()
    logger.info("Outlook reply sent for entry_id=%s…", entry_id[:24])
    return {"ok": True, "entry_id": entry_id}
