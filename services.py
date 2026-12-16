from __future__ import annotations

import base64
import ctypes
import html
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
import zipfile
from ctypes import wintypes
from typing import Any, Dict, List, Tuple
from xml.sax.saxutils import escape


class DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


def _blob(data: bytes) -> Tuple[DATA_BLOB, Any]:
    buffer = ctypes.create_string_buffer(data)
    return (
        DATA_BLOB(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte))),
        buffer,
    )


def protect_secret(value: str) -> str:
    if not value:
        return ""
    incoming, keep = _blob(value.encode("utf-8"))
    outgoing = DATA_BLOB()
    if not ctypes.windll.crypt32.CryptProtectData(
        ctypes.byref(incoming),
        "羽墨 API Key",
        None,
        None,
        None,
        0,
        ctypes.byref(outgoing),
    ):
        raise ctypes.WinError()
    try:
        return base64.b64encode(
            ctypes.string_at(outgoing.pbData, outgoing.cbData)
        ).decode("ascii")
    finally:
        ctypes.windll.kernel32.LocalFree(outgoing.pbData)


def unprotect_secret(value: str) -> str:
    if not value:
        return ""
    try:
        incoming, keep = _blob(base64.b64decode(value))
        outgoing = DATA_BLOB()
        if not ctypes.windll.crypt32.CryptUnprotectData(
            ctypes.byref(incoming), None, None, None, None, 0, ctypes.byref(outgoing)
        ):
            return ""
        try:
            return ctypes.string_at(outgoing.pbData, outgoing.cbData).decode("utf-8")
        finally:
            ctypes.windll.kernel32.LocalFree(outgoing.pbData)
    except Exception:
        return ""


DEFAULT_AI = {
    "name": "默认配置",
    "base_url": "https://api.openai.com/v1",
    "model": "gpt-4.1-mini",
    "api_key": "",
    "temperature": 0.5,
    "max_tokens": 3000,
    "style_guide": "",
}

ACTION_PROMPTS = {
    "综合点评": "从情节推进、叙事节奏、人物动机、语言表达和读者体验五个维度点评。引用必要短句定位问题，并给出分优先级的修改建议。不要重写全文。",
    "润色文字": "润色正文，保留原意、事件顺序、人物信息和段落结构。只输出修改后的正文，不要解释。",
    "扩写细节": "在不新增关键设定和人物的前提下扩写正文，加强动作、感官或心理细节。只输出修改后的正文。",
    "精简压缩": "压缩正文，删除重复、赘述和弱信息，保留关键情节与语气。只输出修改后的正文。",
    "调整语气": "按用户指定的语气改写，保持事实、人物关系与事件顺序不变。只输出修改后的正文。",
    "逻辑检查": "检查设定、因果、时间顺序、人物行为与信息前后一致性。列出问题、证据和建议，不要重写全文。",
    "指定任务": "严格执行用户要求。若要求重写，只输出改写正文；若要求分析，则用清晰的小标题回答。",
}


class AIClient:
    @staticmethod
    def call(
        settings: Dict[str, Any],
        action: str,
        text: str,
        instruction: str,
        context: str,
        work_title: str,
        chapter_title: str,
        timeout: int = 120,
    ) -> str:
        base_url = str(settings.get("base_url", "")).strip().rstrip("/")
        model = str(settings.get("model", "")).strip()
        api_key = str(settings.get("api_key", "")).strip()
        if not base_url or not model or not api_key:
            raise ValueError("请先在设置中填写 API 地址、模型和 API Key")
        endpoint = (
            base_url
            if base_url.endswith("/chat/completions")
            else base_url + "/chat/completions"
        )
        style = str(settings.get("style_guide", "")).strip()
        system = "你是一位严谨、尊重作者意图的中文写作编辑。不要编造未提供的设定。回答要具体、可执行，并保持人物、视角、时态与事实一致。"
        if style:
            system += "\n\n作者固定写作规则：\n" + style
        system += "\n\n本次任务：" + ACTION_PROMPTS.get(
            action, ACTION_PROMPTS["指定任务"]
        )
        sections = [f"作品：{work_title}", f"章节：{chapter_title}"]
        if context:
            sections.append("可参考的作品资料：\n" + context)
        if instruction:
            sections.append("用户要求：\n" + instruction)
        sections.append("待处理正文：\n" + text)
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": "\n\n".join(sections)},
            ],
            "temperature": float(settings.get("temperature", 0.5)),
            "max_tokens": int(settings.get("max_tokens", 3000)),
        }
        request = urllib.request.Request(
            endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + api_key,
                "User-Agent": "Yumo/2.0",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            try:
                message = json.loads(detail).get("error", {}).get("message", detail)
            except json.JSONDecodeError:
                message = detail
            message = str(message).replace(api_key, "***")
            raise RuntimeError(f"AI 请求失败（HTTP {exc.code}）：{message}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"无法连接 AI 服务：{exc.reason}") from exc
        data = json.loads(body)
        if data.get("choices") and data["choices"][0].get("finish_reason") == "length":
            raise RuntimeError(
                "AI 输出被 Token 上限截断，请在配置中提高最大输出 Token 或缩小目标字数后重试"
            )
        content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
        if isinstance(content, list):
            content = "".join(
                str(part.get("text", "")) for part in content if isinstance(part, dict)
            )
        if not isinstance(content, str) or not content.strip():
            raise RuntimeError("AI 服务没有返回有效文本")
        return content.strip()


def decode_document(content: str) -> Dict[str, Any]:
    try:
        data = json.loads(content)
        if isinstance(data, dict) and "text" in data:
            data.setdefault("tags", {})
            return data
    except (json.JSONDecodeError, TypeError):
        pass
    return {"text": content or "", "tags": {}}


def ordered_parts(
    work: Dict[str, Any], documents: List[Dict[str, Any]]
) -> List[Tuple[str, str]]:
    parts: List[Tuple[str, str]] = [("title", work["title"])]
    if work.get("description"):
        parts.append(("description", work["description"]))
    volumes = sorted(
        (d for d in documents if d["type"] == "volume" and not d.get("deleted_at")),
        key=lambda d: d["sort_order"],
    )
    for volume in volumes:
        parts.append(("volume", volume["title"]))
        chapters = sorted(
            (
                d
                for d in documents
                if d["type"] == "chapter"
                and d.get("parent_id") == volume["id"]
                and not d.get("deleted_at")
            ),
            key=lambda d: d["sort_order"],
        )
        for chapter in chapters:
            parts.append(("chapter", chapter["title"]))
            for paragraph in re.split(
                r"\n+", decode_document(chapter.get("content", ""))["text"]
            ):
                if paragraph.strip():
                    parts.append(("paragraph", paragraph.strip()))
    roots = sorted(
        (
            d
            for d in documents
            if d["type"] == "chapter"
            and not d.get("parent_id")
            and not d.get("deleted_at")
        ),
        key=lambda d: d["sort_order"],
    )
    for chapter in roots:
        parts.append(("chapter", chapter["title"]))
        for paragraph in re.split(
            r"\n+", decode_document(chapter.get("content", ""))["text"]
        ):
            if paragraph.strip():
                parts.append(("paragraph", paragraph.strip()))
    return parts
