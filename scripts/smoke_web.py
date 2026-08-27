"""Smoke-test live web pages and APIs."""
import json
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8000"


def check(path: str, timeout: int = 15) -> None:
    url = f"{BASE}{path}"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            body = resp.read()
            print(f"{path} {resp.status} len={len(body)}")
            if path == "/api/filters/options":
                data = json.loads(body)
                print("  folders:", data.get("folders"))
            if path == "/api/stats":
                data = json.loads(body)
                print("  total:", data.get("total"), "monitored:", data.get("monitored_folder_count"))
    except urllib.error.HTTPError as exc:
        print(f"{path} HTTP {exc.code}")
    except Exception as exc:
        print(f"{path} ERROR {exc}")


if __name__ == "__main__":
    for p in ["/", "/emails", "/settings", "/sandbox"]:
        check(p)
    for p in ["/api/stats", "/api/emails", "/api/filters/options", "/api/events/count"]:
        check(p)
    check("/api/settings/outlook-folders", timeout=60)
