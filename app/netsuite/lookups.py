from __future__ import annotations

from typing import Any

from app.netsuite.cases import sanitize_search
from app.netsuite.connection import NetSuiteConnection, NetSuiteError


class LookupsService:
    def __init__(self, connection: NetSuiteConnection) -> None:
        self.connection = connection

    def options(self) -> dict[str, list[dict[str, str]]]:
        return {
            "priorities": self._distinct_ref("priority"),
            "statuses": self._distinct_ref("status"),
            "technicians": self._distinct_ref("assigned"),
            "caseTypes": self._named_records(
                "SELECT id, name FROM customrecord_nx_case_type WHERE isinactive = 'F'"
            ),
            "categories": self._named_records(
                "SELECT id, name FROM SupportCaseType WHERE isinactive = 'F'"
            ),
            "timeZones": self._distinct_ref("custevent_nx_time_zone"),
        }

    def search_projects(self, q: str | None = None, *, limit: int = 25) -> dict[str, Any]:
        sql = (
            "SELECT id, entityid, companyname, customer, "
            "BUILTIN.DF(customer) AS customername "
            "FROM job WHERE isinactive = 'F'"
        )
        term = sanitize_search(q)
        if term:
            like = f"'%{term.lower()}%'"
            sql += (
                f" AND (LOWER(entityid) LIKE {like} "
                f"OR LOWER(companyname) LIKE {like} "
                f"OR LOWER(BUILTIN.DF(customer)) LIKE {like})"
            )
        sql += " ORDER BY entityid"
        payload = self.connection.suiteql(sql, limit=limit)
        items = [_project_item(row) for row in payload.get("items", [])]
        return _collection(payload, items, limit)

    def get_project(self, project_id: str) -> dict[str, Any]:
        _require_id(project_id, "projectId")
        sql = (
            "SELECT id, entityid, companyname, customer, "
            "BUILTIN.DF(customer) AS customername "
            f"FROM job WHERE id = {project_id}"
        )
        payload = self.connection.suiteql(sql, limit=1)
        items = payload.get("items") or []
        if not items:
            raise NetSuiteError(f"Project {project_id} was not found", status_code=404)
        return _project_item(items[0])

    def search_customers(self, q: str | None = None, *, limit: int = 25) -> dict[str, Any]:
        sql = "SELECT id, entityid, companyname FROM customer WHERE isinactive = 'F'"
        term = sanitize_search(q)
        if term:
            like = f"'%{term.lower()}%'"
            sql += (
                f" AND (LOWER(entityid) LIKE {like} OR LOWER(companyname) LIKE {like})"
            )
        sql += " ORDER BY companyname"
        payload = self.connection.suiteql(sql, limit=limit)
        items = [_customer_item(row) for row in payload.get("items", [])]
        return _collection(payload, items, limit)

    def search_contacts(
        self,
        *,
        customer_id: str | None = None,
        project_id: str | None = None,
        q: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        parent_customer = customer_id
        if not parent_customer and project_id:
            parent_customer = self.get_project(project_id).get("customerId")
        if not parent_customer:
            raise ValueError("customerId or projectId is required to load contacts")
        _require_id(parent_customer, "customerId")

        sql = (
            "SELECT id, entityid, email, phone, company "
            f"FROM contact WHERE isinactive = 'F' AND company = {parent_customer}"
        )
        term = sanitize_search(q)
        if term:
            like = f"'%{term.lower()}%'"
            sql += (
                f" AND (LOWER(entityid) LIKE {like} OR LOWER(email) LIKE {like})"
            )
        sql += " ORDER BY entityid"
        payload = self.connection.suiteql(sql, limit=limit)
        items = [_contact_item(row) for row in payload.get("items", [])]
        return _collection(payload, items, limit)

    def _named_records(self, sql: str) -> list[dict[str, str]]:
        payload = self.connection.suiteql(sql, limit=100)
        items = []
        for row in payload.get("items", []):
            record_id = row.get("id")
            name = row.get("name")
            if record_id and name:
                items.append({"id": str(record_id), "name": str(name)})
        return items

    def _distinct_ref(self, field: str) -> list[dict[str, str]]:
        sql = (
            f"SELECT DISTINCT {field} AS id, BUILTIN.DF({field}) AS name "
            f"FROM supportCase WHERE {field} IS NOT NULL"
        )
        payload = self.connection.suiteql(sql, limit=100)
        items = []
        seen: set[str] = set()
        for row in payload.get("items", []):
            record_id = row.get("id")
            name = row.get("name")
            if not record_id or not name:
                continue
            key = str(record_id)
            if key in seen:
                continue
            seen.add(key)
            items.append({"id": key, "name": str(name)})
        items.sort(key=lambda item: item["name"].lower())
        return items


def _project_item(row: dict[str, Any]) -> dict[str, Any]:
    entity_id = row.get("entityid") or ""
    company_name = row.get("companyname") or ""
    name = " — ".join(part for part in (entity_id, company_name) if part) or str(row.get("id"))
    return {
        "id": str(row.get("id")),
        "name": name,
        "customerId": str(row["customer"]) if row.get("customer") else None,
        "customerName": row.get("customername") or None,
    }


def _customer_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row.get("id")),
        "name": row.get("companyname") or row.get("entityid") or str(row.get("id")),
    }


def _contact_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row.get("id")),
        "name": row.get("entityid") or str(row.get("id")),
        "email": row.get("email") or "",
        "phone": row.get("phone") or "",
        "customerId": str(row["company"]) if row.get("company") else None,
    }


def _collection(payload: dict[str, Any], items: list[dict[str, Any]], limit: int) -> dict[str, Any]:
    return {
        "items": items,
        "count": payload.get("count", len(items)),
        "hasMore": payload.get("hasMore", False),
        "offset": payload.get("offset", 0),
        "totalResults": payload.get("totalResults", len(items)),
        "limit": limit,
    }


def _require_id(value: str, field_name: str) -> None:
    if not _is_id(value):
        raise ValueError(f"{field_name} must be a numeric internal id")


def _is_id(value: str | None) -> bool:
    if value is None:
        return False
    text = str(value).strip()
    if text.startswith("-"):
        return text[1:].isdigit()
    return text.isdigit()
