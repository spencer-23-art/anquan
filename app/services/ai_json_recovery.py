import json
import re
from typing import Optional

_TRAILING_COMMA_RE = re.compile(r",\s*([}\]])")
_JSON_KEY_MARKER_RE = re.compile(r'"(?:type|summary|permits|items|content)"\s*:')


def strip_ai_wrappers(content: str) -> str:
    """Strip reasoning tags and markdown code fences around AI JSON output."""
    text = str(content or "").strip()
    if not text:
        return ""

    text = re.sub(r"<think>[\s\S]*?</think>", "", text, flags=re.IGNORECASE).strip()
    if "</think>" in text:
        text = text.split("</think>")[-1].strip()

    if text.startswith("```json"):
        text = text[7:].strip()
    elif text.startswith("```"):
        text = text[3:].strip()
    if text.endswith("```"):
        text = text[:-3].strip()

    return text


def looks_like_raw_json(text: str) -> bool:
    """Detect raw or truncated JSON payloads so they never render as numbered questions."""
    stripped = strip_ai_wrappers(text)
    if not stripped:
        return False
    if stripped.startswith(("{", "[")):
        return True
    return bool(_JSON_KEY_MARKER_RE.search(stripped))


def _try_load_dict(candidate: str) -> Optional[dict]:
    if not candidate:
        return None
    for text in (candidate, _TRAILING_COMMA_RE.sub(r"\1", candidate)):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            continue
    return None


def _decode_json_field_string(
    text: str,
    field_name: str,
    *,
    allow_unclosed: bool = False,
) -> str:
    match = re.search(rf'"{re.escape(field_name)}"\s*:\s*(?=")', text)
    if not match:
        return ""

    quote_pos = match.end()
    decoder = json.JSONDecoder()
    try:
        value, _ = decoder.raw_decode(text, quote_pos)
        return value.strip() if isinstance(value, str) else ""
    except json.JSONDecodeError:
        if not allow_unclosed:
            return ""

    tail = text[quote_pos + 1 :]
    chars: list[str] = []
    escaped = False
    for ch in tail:
        if escaped:
            if ch == "n":
                chars.append("\n")
            elif ch == "t":
                chars.append("\t")
            elif ch == "r":
                continue
            else:
                chars.append(ch)
            escaped = False
            continue
        if ch == "\\":
            escaped = True
            continue
        if ch == '"':
            break
        chars.append(ch)
    return "".join(chars).strip()


def _decode_object_array(text: str, field_name: str) -> list[dict]:
    match = re.search(rf'"{re.escape(field_name)}"\s*:\s*\[', text)
    if not match:
        return []

    decoder = json.JSONDecoder()
    pos = match.end()
    length = len(text)
    recovered: list[dict] = []

    while pos < length:
        while pos < length and text[pos] in " \t\r\n,":
            pos += 1
        if pos >= length or text[pos] == "]":
            break
        if text[pos] != "{":
            break
        try:
            obj, next_pos = decoder.raw_decode(text, pos)
        except json.JSONDecodeError:
            break
        if isinstance(obj, dict):
            recovered.append(obj)
        pos = next_pos

    return recovered


def parse_ai_json_response(raw_content: str) -> Optional[dict]:
    """Parse AI JSON responses and recover complete items when output is truncated."""
    text = strip_ai_wrappers(raw_content)
    if not text:
        return None

    direct = _try_load_dict(text)
    if direct is not None:
        return direct

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        sliced = _try_load_dict(text[start : end + 1].strip())
        if sliced is not None:
            return sliced

    is_checklist = bool(
        re.search(r'"type"\s*:\s*"checklist"', text)
        or re.search(r'"items"\s*:\s*\[', text)
    )
    if is_checklist:
        items = _decode_object_array(text, "items")
        if items:
            return {
                "type": "checklist",
                "summary": _decode_json_field_string(text, "summary"),
                "permits": _decode_object_array(text, "permits"),
                "items": items,
            }
        return None

    if re.search(r'"type"\s*:\s*"question"', text):
        content = _decode_json_field_string(text, "content", allow_unclosed=True)
        if content:
            return {"type": "question", "content": content}

    return None
