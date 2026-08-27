"""Tests for HTML sanitizer."""

from app.web.services.html_sanitizer import HtmlSanitizer


def test_sanitize_removes_script():
    html = '<p>Hello</p><script>alert("xss")</script>'
    result = HtmlSanitizer.sanitize(html)
    assert result is not None
    assert "<script>" not in result
    assert "Hello" in result


def test_sanitize_removes_event_handlers():
    html = '<p onclick="alert(1)">Click me</p>'
    result = HtmlSanitizer.sanitize(html)
    assert result is not None
    assert "onclick" not in result


def test_sanitize_preserves_safe_tags():
    html = "<p><strong>Bold</strong> and <a href='https://example.com'>link</a></p>"
    result = HtmlSanitizer.sanitize(html)
    assert "<strong>" in result
    assert "<a " in result


def test_sanitize_empty_returns_none():
    assert HtmlSanitizer.sanitize(None) is None
    assert HtmlSanitizer.sanitize("") is None
    assert HtmlSanitizer.sanitize("   ") is None


def test_render_body_prefers_html():
    result = HtmlSanitizer.render_body("<p>HTML</p>", "Plain")
    assert result["display_mode"] == "html"
    assert result["body_html"] is not None


def test_render_body_falls_back_to_text():
    result = HtmlSanitizer.render_body(None, "Plain text only")
    assert result["display_mode"] == "text"
    assert result["body_text"] == "Plain text only"
