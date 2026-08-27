"""HTML sanitization for email body content."""

from __future__ import annotations

import bleach

ALLOWED_TAGS = [
    "a", "abbr", "b", "blockquote", "br", "caption", "code", "div", "em",
    "h1", "h2", "h3", "h4", "h5", "h6", "hr", "i", "img", "li", "ol", "p",
    "pre", "span", "strong", "sub", "sup", "table", "tbody", "td", "th",
    "thead", "tr", "u", "ul",
]

ALLOWED_ATTRIBUTES = {
    "a": ["href", "title"],
    "img": ["src", "alt", "title", "width", "height"],
    "td": ["colspan", "rowspan"],
    "th": ["colspan", "rowspan"],
}

ALLOWED_PROTOCOLS = ["http", "https", "mailto"]


class HtmlSanitizer:
    """Sanitizes HTML email content to prevent script execution."""

    @staticmethod
    def sanitize(html: str | None) -> str | None:
        """Return sanitized HTML or None if input is empty."""
        if not html or not html.strip():
            return None
        cleaned = bleach.clean(
            html,
            tags=ALLOWED_TAGS,
            attributes=ALLOWED_ATTRIBUTES,
            protocols=ALLOWED_PROTOCOLS,
            strip=True,
        )
        return cleaned if cleaned.strip() else None

    @staticmethod
    def render_body(body_html: str | None, body_text: str | None) -> dict[str, str | None]:
        """Return sanitized HTML and plain text for display."""
        sanitized_html = HtmlSanitizer.sanitize(body_html)
        return {
            "body_html": sanitized_html,
            "body_text": body_text,
            "display_mode": "html" if sanitized_html else "text",
        }
