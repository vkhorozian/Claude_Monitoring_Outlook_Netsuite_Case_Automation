from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

from app.netsuite.connection import NetSuiteConnection

CASE_RECORD_TYPE = "supportCase"
LIST_SELECT = (
    "id, casenumber, title, email, phone, startdate, lastmodifieddate, "
    "BUILTIN.DF(status) AS statusname, "
    "BUILTIN.DF(priority) AS priorityname, "
    "BUILTIN.DF(assigned) AS assignedname, "
    "BUILTIN.DF(company) AS companyname"
)
SAFE_SEARCH = re.compile(r"[^a-zA-Z0-9@._+\- ]+")
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME_FRAGMENT = re.compile(r"(\d{1,2}):(\d{2})")
SKIP_DETAIL_KEYS = {
    "links",
    "escalateHist",
    "escalateTo",
    "issues",
    "statusHistory",
    "timeItem",
    "emailEmployees",
}


class CaseService:
    def __init__(self, connection: NetSuiteConnection) -> None:
        self.connection = connection

    def list(self, *, limit: int = 20, offset: int = 0, q: str | None = None) -> dict[str, Any]:
        return self.connection.list_records(
            CASE_RECORD_TYPE,
            limit=limit,
            offset=offset,
            q=q,
        )

    def get(self, internal_id: str | int) -> dict[str, Any]:
        return serialize_case(self.connection.get_record(CASE_RECORD_TYPE, internal_id))

    def create(self, data: dict[str, Any]) -> dict[str, Any]:
        title = str(data.get("title") or "").strip()
        project_id = _optional_id(data.get("projectId"), "projectId")
        if not title:
            raise ValueError("title is required")
        if not project_id:
            raise ValueError("projectId is required")

        customer_id = _optional_id(data.get("customerId"), "customerId")
        contact_id = _optional_id(data.get("contactId"), "contactId")
        case_type_id = _optional_id(data.get("caseTypeId"), "caseTypeId")
        category_id = _optional_id(data.get("categoryId"), "categoryId")
        priority_id = _optional_id(data.get("priorityId"), "priorityId")
        assigned_id = _optional_id(data.get("assignedId"), "assignedId")
        time_zone_id = _optional_id(data.get("timeZoneId"), "timeZoneId")
        email = str(data.get("email") or "").strip()
        details = str(data.get("details") or "").strip()
        now = datetime.now()
        start_date = normalize_start_date(data.get("startDate"), reference=now) or ""
        start_time = normalize_start_time(data.get("startTime")) or ""
        if email and "@" not in email:
            raise ValueError("email must be a valid email address")
        if not time_zone_id:
            time_zone_id = self._default_time_zone_id()
        if not time_zone_id:
            raise ValueError("timeZoneId is required")
        if not start_date:
            start_date = now.date().isoformat()
        if not start_time:
            start_time = now.strftime("%H:%M")

        case_type_hint = str(data.get("caseTypeHint") or "").strip() or None
        priority_hint = str(data.get("priorityHint") or "").strip() or None
        category_hint = str(data.get("categoryHint") or "").strip() or None

        if not case_type_id:
            case_type_id = self._resolve_case_type_id(case_type_hint)
        if not assigned_id:
            assigned_id = self._default_assigned_id()
        if not priority_id:
            priority_id = self._resolve_priority_id(priority_hint)
        if not category_id:
            category_id = self._resolve_category_id(category_hint)

        if not case_type_id:
            raise ValueError("caseTypeId is required and no default case type was found")
        if not assigned_id:
            raise ValueError("assignedId is required and no default technician was found")

        payload: dict[str, Any] = {
            "title": title,
            "company": {"id": project_id},
            "custevent_nx_time_zone": {"id": time_zone_id},
            "custevent_nx_start_date": start_date,
            "custevent_nx_start_time": start_time,
            "custevent_nx_case_type": {"id": case_type_id},
            "assigned": {"id": assigned_id},
        }
        if customer_id:
            payload["custevent_nx_customer"] = {"id": customer_id}
        if contact_id:
            payload["contact"] = {"id": contact_id}
        if email:
            payload["email"] = email
        if category_id:
            payload["category"] = {"id": category_id}
        if priority_id:
            payload["priority"] = {"id": priority_id}
        if details:
            payload["custevent_nx_case_details"] = details

        new_id = self.connection.create_record(CASE_RECORD_TYPE, payload)
        created = self.get(new_id)
        return {
            "id": created.get("id") or new_id,
            "caseNumber": created.get("caseNumber"),
            "title": created.get("title") or title,
        }

    def _default_time_zone_id(self) -> str | None:
        payload = self.connection.suiteql(
            "SELECT DISTINCT custevent_nx_time_zone AS id "
            "FROM supportCase WHERE custevent_nx_time_zone IS NOT NULL",
            limit=50,
        )
        ids = [str(row["id"]) for row in payload.get("items", []) if row.get("id")]
        if "10" in ids:
            return "10"
        return ids[0] if ids else None

    def _list_case_types(self) -> list[dict[str, str]]:
        payload = self.connection.suiteql(
            "SELECT id, name FROM customrecord_nx_case_type WHERE isinactive = 'F'",
            limit=100,
        )
        return _named_rows(payload)

    def _list_categories(self) -> list[dict[str, str]]:
        payload = self.connection.suiteql(
            "SELECT id, name FROM SupportCaseType WHERE isinactive = 'F'",
            limit=100,
        )
        return _named_rows(payload)

    def _list_priorities(self) -> list[dict[str, str]]:
        payload = self.connection.suiteql(
            "SELECT DISTINCT priority AS id, BUILTIN.DF(priority) AS name "
            "FROM supportCase WHERE priority IS NOT NULL",
            limit=50,
        )
        return _named_rows(payload)

    def _list_technicians(self) -> list[dict[str, str]]:
        payload = self.connection.suiteql(
            "SELECT DISTINCT assigned AS id, BUILTIN.DF(assigned) AS name "
            "FROM supportCase WHERE assigned IS NOT NULL",
            limit=50,
        )
        return _named_rows(payload)

    def _resolve_case_type_id(self, hint: str | None) -> str | None:
        return match_named_option(
            hint,
            self._list_case_types(),
            fallback_names=("Warranty", "SMA", "Billable"),
        )

    def _resolve_category_id(self, hint: str | None) -> str | None:
        return match_category_option(
            hint,
            self._list_categories(),
            fallback_names=("Problem", "Concern", "Question"),
        )

    def _resolve_priority_id(self, hint: str | None) -> str | None:
        return match_priority_id(hint, self._list_priorities())

    def _default_assigned_id(self) -> str | None:
        options = [
            opt for opt in self._list_technicians()
            if opt.get("id") != "526" and opt.get("name", "").lower() != "fsm technician"
        ]
        return match_named_option(
            None,
            options,
            fallback_names=("Tony Dimidis", "Justin Moore", "Darius Broom"),
        )

    def search(
        self,
        *,
        q: str | None = None,
        status: str | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> dict[str, Any]:
        clauses: list[str] = []
        term = sanitize_search(q)
        if term:
            like = f"'%{term.lower()}%'"
            clauses.append(
                "("
                f"LOWER(casenumber) LIKE {like} OR "
                f"LOWER(title) LIKE {like} OR "
                f"LOWER(email) LIKE {like} OR "
                f"LOWER(id) LIKE {like} OR "
                f"LOWER(BUILTIN.DF(company)) LIKE {like} OR "
                f"LOWER(BUILTIN.DF(assigned)) LIKE {like}"
                ")"
            )
        status_term = sanitize_search(status)
        if status_term:
            clauses.append(f"LOWER(BUILTIN.DF(status)) = '{status_term.lower()}'")

        sql = f"SELECT {LIST_SELECT} FROM supportCase"
        if clauses:
            sql = f"{sql} WHERE {' AND '.join(clauses)}"
        sql = f"{sql} ORDER BY lastmodifieddate DESC, id DESC"

        payload = self.connection.suiteql(sql, limit=limit, offset=offset)
        items = [serialize_list_item(item) for item in payload.get("items", [])]
        return {
            "items": items,
            "count": payload.get("count", len(items)),
            "hasMore": payload.get("hasMore", False),
            "offset": payload.get("offset", offset),
            "totalResults": payload.get("totalResults", len(items)),
        }


def sanitize_search(value: str | None) -> str:
    if not value:
        return ""
    cleaned = SAFE_SEARCH.sub("", value).strip()
    return cleaned[:80]


def normalize_start_date(value: Any, *, reference: datetime | None = None) -> str | None:
    """Return YYYY-MM-DD for NetSuite LocalDate fields, or None if not parseable."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if ISO_DATE.match(text):
        return text

    ref = (reference or datetime.now()).date()
    lower = text.lower()
    if lower in {"today", "asap", "now"}:
        return ref.isoformat()
    if lower == "tomorrow":
        return (ref + timedelta(days=1)).isoformat()

    for fmt in ("%m/%d/%Y", "%Y/%m/%d", "%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def normalize_start_time(value: Any) -> str | None:
    """Return HH:MM for NetSuite time fields, or None if not parseable."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None

    for sep in (" - ", " – ", " to ", "-"):
        if sep in text:
            text = text.split(sep, 1)[0].strip()
            break

    match = TIME_FRAGMENT.search(text)
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    if 0 <= hour <= 23 and 0 <= minute <= 59:
        return f"{hour:02d}:{minute:02d}"
    return None


def _named_rows(payload: dict[str, Any]) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    for row in payload.get("items", []):
        record_id = row.get("id")
        name = row.get("name")
        if record_id and name:
            items.append({"id": str(record_id), "name": str(name)})
    return items


def match_named_option(
    hint: str | None,
    options: list[dict[str, str]],
    *,
    fallback_names: tuple[str, ...] = (),
) -> str | None:
    if not options:
        return None

    if hint:
        needle = hint.strip().lower()
        for opt in options:
            if opt["name"].lower() == needle:
                return opt["id"]
        for opt in options:
            name = opt["name"].lower()
            if needle in name or name in needle:
                return opt["id"]
        if "warranty" in needle:
            for opt in options:
                if "warranty" in opt["name"].lower():
                    return opt["id"]
        if any(word in needle for word in ("incident", "service")):
            for preferred in ("billable", "sma", "warranty"):
                for opt in options:
                    if opt["name"].lower() == preferred:
                        return opt["id"]

    for preferred in fallback_names:
        for opt in options:
            if opt["name"].lower() == preferred.lower():
                return opt["id"]
    return options[0]["id"]


def match_category_option(
    hint: str | None,
    options: list[dict[str, str]],
    *,
    fallback_names: tuple[str, ...] = (),
) -> str | None:
    if hint:
        needle = hint.strip().lower()
        if any(word in needle for word in ("hardware", "problem", "incident", "outage", "offline")):
            for opt in options:
                if opt["name"].lower() == "problem":
                    return opt["id"]
    return match_named_option(hint, options, fallback_names=fallback_names)


def match_priority_id(hint: str | None, options: list[dict[str, str]]) -> str | None:
    if not options:
        return None
    if hint:
        needle = hint.strip().lower()
        if needle in {"high", "urgent"}:
            for opt in options:
                if opt["name"].lower() == "high":
                    return opt["id"]
        if needle in {"normal", "medium", "low"}:
            for opt in options:
                if opt["name"].lower() == "medium":
                    return opt["id"]
    for opt in options:
        if opt["name"].lower() == "medium":
            return opt["id"]
    return options[0]["id"]


def _optional_id(value: Any, field_name: str) -> str | None:
    if value is None or str(value).strip() == "":
        return None
    text = str(value).strip()
    valid = text[1:].isdigit() if text.startswith("-") else text.isdigit()
    if not valid:
        raise ValueError(f"{field_name} must be a numeric internal id")
    return text


def serialize_list_item(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": item.get("id"),
        "caseNumber": item.get("casenumber"),
        "title": item.get("title"),
        "email": item.get("email"),
        "phone": item.get("phone"),
        "startDate": item.get("startdate"),
        "lastModified": item.get("lastmodifieddate"),
        "status": item.get("statusname"),
        "priority": item.get("priorityname"),
        "assigned": item.get("assignedname"),
        "company": item.get("companyname"),
    }


def serialize_case(record: dict[str, Any]) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for key, value in record.items():
        if key in SKIP_DETAIL_KEYS:
            continue
        fields[key] = _normalize_value(value)
    return {
        "id": record.get("id"),
        "caseNumber": record.get("caseNumber") or record.get("origCaseNumber"),
        "title": record.get("title"),
        "status": _ref_name(record.get("status")),
        "priority": _ref_name(record.get("priority")),
        "stage": record.get("stage"),
        "assigned": _ref_name(record.get("assigned")),
        "company": _ref_name(record.get("company")),
        "contact": _ref_name(record.get("contact")),
        "email": record.get("email"),
        "phone": record.get("phone"),
        "startDate": record.get("startDate") or record.get("createdDate"),
        "endDate": record.get("endDate"),
        "lastModified": record.get("lastModifiedDate"),
        "details": record.get("custevent_nx_case_details"),
        "fields": fields,
    }


def _normalize_value(value: Any) -> Any:
    if isinstance(value, dict):
        name = value.get("refName")
        if name:
            return {"id": value.get("id"), "name": name}
        if "links" in value and set(value.keys()) <= {"links", "count"}:
            return None
    return value


def _ref_name(value: Any) -> str | None:
    if isinstance(value, dict):
        return value.get("refName") or value.get("name")
    if value is None:
        return None
    return str(value)
