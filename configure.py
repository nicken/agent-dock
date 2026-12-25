"""Edit a single top-level VS Code setting without rewriting JSONC comments."""
import hashlib
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from integrations import replace

KEY = "chatgpt.cliExecutable"
BRIDGE = (Path(sys.executable) if getattr(sys, "frozen", False)
          else Path(__file__).resolve()).with_name("codex-bridge")
SETTINGS = Path.home() / "Library/Application Support/Code/User/settings.json"
LEGACY = {"63550c77cf96286a668f7efe950ec505af5942e879031e167ab8209786e07b75",
          "e31604dbf708aac9e717363f10889454882befc7cd9271efeb7dade1fb45a55b"}
TOKENS = re.compile(r'"(?:\\.|[^"\\])*"|//[^\r\n]*|/\*.*?\*/', re.S)


def parse(text):
    clean = TOKENS.sub(lambda m: m[0] if m[0][0] == '"' else " " * len(m[0]), text)
    clean = re.sub(r'"(?:\\.|[^"\\])*"|,(?=\s*[}\]])',
                   lambda m: " " if m[0] == "," else m[0], clean)
    # Check shape and scan top-level members with offsets into the original text.
    doc = json.loads(clean)
    if not isinstance(doc, dict):
        raise ValueError("VS Code 设置不是对象")
    start = clean.index("{") + 1
    cursor = start
    fields = {}
    decoder = json.JSONDecoder()
    while True:
        pos = cursor + len(clean[cursor:]) - len(clean[cursor:].lstrip())
        if clean[pos] == "}":
            return doc, fields, start
        key, end = decoder.raw_decode(clean, pos)
        if key in fields:
            raise ValueError("VS Code 存在重复配置键")
        at = clean.index(":", end)+1
        at += len(clean[at:]) - len(clean[at:].lstrip())
        _, end = decoder.raw_decode(clean, at)
        fields[key] = (cursor, pos, at, end)
        cursor = end
        comma = re.match(r"\s*,", clean[end:])
        if comma:
            cursor += comma.end()


def legacy(value):
    if not isinstance(value, str):
        return False
    file = Path(value)
    return (file.is_absolute() and file.name == "codex-bridge" and file.is_file()
            and file.stat().st_size < 16384 and hashlib.sha256(file.read_bytes()).hexdigest() in LEGACY)


def plan(path, enable, bridge=BRIDGE):
    if path.is_symlink():
        raise ValueError("VS Code 设置为链接，已保留")
    raw = path.read_bytes() if path.exists() else None
    text = raw.decode("utf-8-sig") if raw is not None else "{}"
    doc, fields, start = parse(text)
    encoded = json.dumps(str(bridge), ensure_ascii=False)
    if KEY in doc:
        old = doc[KEY]
        if old != str(bridge) and not legacy(old):
            if not enable and old != str(bridge.resolve()):
                return path, raw, raw
            raise ValueError("已有自定义 Codex 启动器，已保留")
        cursor, pos, at, end = fields[KEY]
        if enable:
            text = text[:at] + encoded + text[end:]
        else:
            prefix = text[cursor:pos]
            if prefix in ("\n    ", "\r\n    "):
                pos = cursor
            tail = re.match(r'\s*,', text[end:])
            if tail:
                end += tail.end()
            # JSONC permits a trailing comma after the previous key.
            text = text[:pos] + text[end:]
            del doc[KEY]
    elif enable:
        pair = '\n    "' + KEY + '": ' + encoded + ("," if doc else "")
        text = text[:start] + pair + text[start:]
    else:
        return path, raw, raw
    if enable:
        if not bridge.is_file() or not os.access(bridge, os.X_OK):
            raise ValueError("找不到可执行的内置启动器")
        doc[KEY] = str(bridge)
    if parse(text)[0] != doc:
        raise ValueError("配置复核失败，未写入")
    bom = b"\xef\xbb\xbf" if raw and raw.startswith(b"\xef\xbb\xbf") else b""
    return path, raw, bom + text.encode()


def edit(path, enable):
    return replace(*plan(path, enable))


if __name__ == "__main__":
    if sys.argv[1:] not in (["enable"], ["disable"]):
        sys.exit("configure.py enable | disable")
    changed = edit(SETTINGS, sys.argv[1] == "enable")
    print("已更新" if changed else "无需更改", KEY, "· 重载窗口后生效")
