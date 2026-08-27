"""Outlook Desktop email provider using COM automation."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from app.email.models import RawEmail
from app.email.provider import EmailProvider

logger = logging.getLogger(__name__)

# Outlook OlImportance enum values
IMPORTANCE_MAP = {
    0: "low",
    1: "normal",
    2: "high",
}


class OutlookEmailProvider(EmailProvider):
    """Email provider implementation for locally installed Outlook Desktop."""

    def __init__(self) -> None:
        self._outlook = None
        self._namespace = None
        self._connected = False
        self._com_initialized = False

    @property
    def is_connected(self) -> bool:
        return self._connected

    def _initialize_com(self) -> None:
        """Initialize COM on the current thread (required for FastAPI worker threads)."""
        try:
            import pythoncom
        except ImportError as exc:
            raise RuntimeError(
                "pywin32 is required for Outlook integration. Install with: pip install pywin32"
            ) from exc

        try:
            pythoncom.CoInitialize()
            self._com_initialized = True
        except pythoncom.error as exc:
            hr = exc.args[0] if exc.args else None
            # RPC_E_CHANGED_MODE: this thread is already initialized as a different apartment.
            if hr == -2147417850:
                logger.debug("COM already initialized on this thread with a different apartment model")
                return
            raise

    def _uninitialize_com(self) -> None:
        if not self._com_initialized:
            return
        self._com_initialized = False
        try:
            import pythoncom

            pythoncom.CoUninitialize()
        except Exception:
            pass

    def connect(self) -> None:
        """Connect to the Outlook application via COM."""
        try:
            import win32com.client
        except ImportError as exc:
            raise RuntimeError(
                "pywin32 is required for Outlook integration. Install with: pip install pywin32"
            ) from exc

        try:
            self._initialize_com()
            self._outlook = win32com.client.gencache.EnsureDispatch("Outlook.Application")
            self._namespace = self._outlook.GetNamespace("MAPI")
            self._connected = True
            logger.info("Connected to Outlook Desktop")
        except Exception as exc:
            self._connected = False
            self._outlook = None
            self._namespace = None
            self._uninitialize_com()
            logger.error("Failed to connect to Outlook: %s", exc)
            raise RuntimeError(f"Failed to connect to Outlook: {exc}") from exc

    def disconnect(self) -> None:
        """Release Outlook COM references."""
        self._namespace = None
        self._outlook = None
        self._connected = False
        self._uninitialize_com()
        logger.info("Disconnected from Outlook")

    def list_mail_folders(self) -> list[dict[str, str]]:
        """Return mail folders from every Outlook store.

        Each entry has mailbox (store display name), folder (Outlook folder
        name used by ingestion), and path (nested path for the UI).
        """
        if not self._connected or self._namespace is None:
            raise RuntimeError("Outlook provider is not connected")

        results: list[dict[str, str]] = []
        for store in self._namespace.Stores:
            try:
                mailbox = str(store.DisplayName)
                root = store.GetRootFolder()
            except Exception as exc:
                logger.debug("Skipping Outlook store: %s", exc)
                continue
            self._collect_mail_folders(root, mailbox, parent_path="", depth=0, results=results)
        results.sort(key=lambda item: (item["mailbox"].lower(), item["path"].lower()))
        return results

    def _collect_mail_folders(
        self,
        folder,
        mailbox: str,
        parent_path: str,
        depth: int,
        results: list[dict[str, str]],
    ) -> None:
        if depth > 8:
            return
        try:
            name = str(folder.Name)
        except Exception:
            return

        path = f"{parent_path}/{name}" if parent_path else name
        # Skip the store root; only include real mail folders.
        if depth > 0 and self._is_mail_folder(folder):
            results.append({"mailbox": mailbox, "folder": name, "path": path})

        try:
            subfolders = folder.Folders
        except Exception:
            return
        try:
            for subfolder in subfolders:
                self._collect_mail_folders(subfolder, mailbox, path, depth + 1, results)
        except Exception as exc:
            logger.debug("Could not enumerate subfolders of %r: %s", name, exc)

    @staticmethod
    def _is_mail_folder(folder) -> bool:
        try:
            # OlItemType.olMailItem = 0
            return int(folder.DefaultItemType) == 0
        except Exception:
            return False

    def fetch_emails(
        self,
        mailbox: str,
        folder: str,
        since: datetime | None = None,
    ) -> list[RawEmail]:
        """Fetch emails from the specified Outlook mailbox and folder."""
        if not self._connected or self._namespace is None:
            raise RuntimeError("Outlook provider is not connected")

        outlook_folder = self._resolve_folder(mailbox, folder)
        store_id = outlook_folder.StoreID
        mailbox_name = mailbox or self._get_default_mailbox_name(outlook_folder)

        logger.info(
            "Fetching emails from mailbox=%r folder=%r since=%s",
            mailbox_name,
            folder,
            since.isoformat() if since else "all",
        )

        items = outlook_folder.Items
        items.Sort("[ReceivedTime]", True)

        if since is not None:
            since_local = self._to_local_naive(since)
            filter_str = since_local.strftime("[ReceivedTime] >= '%m/%d/%Y %I:%M %p'")
            try:
                items = items.Restrict(filter_str)
            except Exception as exc:
                logger.warning(
                    "Restrict filter failed (%s), falling back to manual filtering",
                    exc,
                )
                items = outlook_folder.Items
                items.Sort("[ReceivedTime]", True)

        raw_emails: list[RawEmail] = []
        item_count = items.Count
        logger.debug("Found %d items in folder", item_count)

        for index in range(1, item_count + 1):
            try:
                item = items.Item(index)
            except Exception as exc:
                logger.warning("Failed to access item at index %d: %s", index, exc)
                continue

            if not self._is_mail_item(item):
                continue

            try:
                raw = self._extract_raw_email(item, store_id, mailbox_name, folder)
            except Exception as exc:
                logger.warning("Failed to extract email at index %d: %s", index, exc)
                continue

            if since is not None and raw.received_time is not None:
                if raw.received_time < since:
                    continue

            raw_emails.append(raw)

        logger.info("Extracted %d mail items from folder %r", len(raw_emails), folder)
        return raw_emails

    def _resolve_folder(self, mailbox: str, folder: str):
        """Resolve an Outlook folder by mailbox and folder name."""
        if mailbox:
            store = self._find_store_by_name(mailbox)
            if store is None:
                raise ValueError(f"Mailbox not found: {mailbox!r}")
            return self._find_folder_in_store(store, folder)

        # Default account: try GetDefaultFolder first for well-known names
        default_folder = self._try_default_folder(folder)
        if default_folder is not None:
            return default_folder

        # Search all stores for the folder name
        for store in self._namespace.Stores:
            try:
                found = self._find_folder_in_store(store, folder)
                if found is not None:
                    return found
            except Exception:
                continue

        raise ValueError(f"Folder not found: {folder!r}")

    def _try_default_folder(self, folder_name: str):
        """Try to resolve well-known folder names via GetDefaultFolder."""
        folder_map = {
            "inbox": 6,
            "sent items": 5,
            "sent": 5,
            "drafts": 16,
            "deleted items": 3,
            "trash": 3,
            "outbox": 4,
            "junk email": 23,
            "junk": 23,
        }
        key = folder_name.strip().lower()
        if key not in folder_map:
            return None
        try:
            return self._namespace.GetDefaultFolder(folder_map[key])
        except Exception:
            return None

    def _find_store_by_name(self, mailbox: str):
        for store in self._namespace.Stores:
            try:
                if store.DisplayName == mailbox:
                    return store
            except Exception:
                continue
        return None

    def _find_folder_in_store(self, store, folder_name: str):
        root = store.GetRootFolder()
        return self._find_folder_recursive(root, folder_name)

    def _find_folder_recursive(self, folder, target_name: str):
        try:
            if folder.Name == target_name:
                return folder
        except Exception:
            pass

        try:
            for subfolder in folder.Folders:
                found = self._find_folder_recursive(subfolder, target_name)
                if found is not None:
                    return found
        except Exception:
            pass
        return None

    def _get_default_mailbox_name(self, folder) -> str:
        try:
            return folder.Store.DisplayName
        except Exception:
            return "default"

    @staticmethod
    def _is_mail_item(item) -> bool:
        try:
            # OlObjectClass.olMail = 43
            return item.Class == 43
        except Exception:
            return False

    def _extract_raw_email(self, item, store_id: str, mailbox: str, folder: str) -> RawEmail:
        attachment_names = []
        attachment_count = 0
        try:
            attachment_count = item.Attachments.Count
            for i in range(1, attachment_count + 1):
                attachment_names.append(item.Attachments.Item(i).FileName)
        except Exception as exc:
            logger.debug("Could not read attachments: %s", exc)

        received_time = None
        try:
            received_time = item.ReceivedTime
            if received_time is not None:
                received_time = self._outlook_datetime_to_utc(received_time)
        except Exception:
            pass

        importance = None
        try:
            importance = IMPORTANCE_MAP.get(item.Importance, str(item.Importance))
        except Exception:
            pass

        internet_message_id = self._get_internet_message_id(item)

        return RawEmail(
            entry_id=str(item.EntryID),
            store_id=str(store_id),
            conversation_id=self._safe_str(getattr(item, "ConversationID", None)),
            internet_message_id=internet_message_id,
            mailbox=mailbox,
            folder=folder,
            sender_name=self._safe_str(getattr(item, "SenderName", None)),
            sender_email=self._get_sender_email(item),
            recipient=self._get_recipients(item, to=True),
            cc=self._get_recipients(item, to=False),
            subject=self._safe_str(getattr(item, "Subject", None)),
            received_time=received_time,
            body_text=self._safe_str(getattr(item, "Body", None)),
            body_html=self._safe_str(getattr(item, "HTMLBody", None)),
            has_attachments=attachment_count > 0,
            attachment_count=attachment_count,
            attachment_names=attachment_names,
            is_read=not bool(getattr(item, "UnRead", True)),
            importance=importance,
        )

    @staticmethod
    def _get_sender_email(item) -> str | None:
        try:
            if item.SenderEmailType == "EX":
                return item.Sender.GetExchangeUser().PrimarySmtpAddress
            return item.SenderEmailAddress
        except Exception:
            try:
                return item.SenderEmailAddress
            except Exception:
                return None

    @staticmethod
    def _get_recipients(item, to: bool) -> str | None:
        try:
            recipients = []
            for recipient in item.Recipients:
                if to and recipient.Type != 1:
                    continue
                if not to and recipient.Type != 2:
                    continue
                name = recipient.Name or recipient.Address
                if name:
                    recipients.append(str(name))
            return "; ".join(recipients) if recipients else None
        except Exception:
            try:
                return str(item.To) if to else str(item.CC)
            except Exception:
                return None

    @staticmethod
    def _get_internet_message_id(item) -> str | None:
        try:
            prop_accessor = item.PropertyAccessor
            return prop_accessor.GetProperty(
                "http://schemas.microsoft.com/mapi/proptag/0x1035001F"
            )
        except Exception:
            return None

    @staticmethod
    def _safe_str(value) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        return text if text else None

    @staticmethod
    def _outlook_datetime_to_utc(dt: datetime) -> datetime:
        """Convert an Outlook COM datetime to UTC.

        pywin32 often returns local wall-clock time with a UTC tzinfo
        (for example 5:08 PM Eastern labeled as 17:08+00:00). Treating
        that value as real UTC makes new mail look hours old and polling
        skips it. Strip the tzinfo and interpret the clock time as local.
        """
        naive = dt.replace(tzinfo=None)
        return naive.astimezone(timezone.utc)

    @staticmethod
    def _to_local_naive(dt: datetime) -> datetime:
        if dt.tzinfo is not None:
            return dt.astimezone().replace(tzinfo=None)
        return dt
