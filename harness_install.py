"""Reversible installation in the user's desktop profile only."""
import hashlib
import json

NAME = "dsh-agent-dock"
ENTRY = b"- insert:\n    - id: agent-dock\n      name: dsh-agent-dock\n"
FILES = ("package.json", "index.js", "client.js")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def plans(home, resources, enable):
    desktop = home / ".dsh/profiles/desktop"
    modules = desktop / "node_modules"
    plugin = modules / NAME
    ipc = home / ".agent-dock/harness"
    patch = desktop / "cordis.patch.yml"
    mark = ipc / "enabled.json"
    for path in (desktop.parent.parent, desktop.parent, desktop, modules, plugin, patch,
                 ipc.parent, ipc, mark, *(plugin / name for name in FILES)):
        if path.is_symlink():
            raise ValueError("Harness 配置含软链接，已保留")
    previous = mark.read_bytes() if mark.exists() else None
    if previous is None and not enable:
        return []
    if not (desktop / "package.json").is_file() and enable:
        raise ValueError("请先启动 DeepSeek Harness 桌面版一次")
    old = json.loads(previous) if previous else {}
    if not isinstance(old, dict) or (previous and old.get("plugin") != NAME):
        raise ValueError("Harness 接入标记不兼容")
    before = patch.read_bytes() if patch.exists() else None
    raw = before or b""
    # Match only our three-line entry. Never reserialize unrelated plugin configuration.
    start = raw.find(ENTRY)
    if start >= 0 and (not previous or (start and raw[start-1:start] != b"\n")):
        raise ValueError("同名 Harness 配置已存在，已保留")
    tail = raw[start + len(ENTRY):] if start >= 0 else b""
    if tail and tail[:1] in (b" ", b"\t"):
        raise ValueError("Harness 接入配置已被修改，已保留")
    rest = raw[:start] + tail if start >= 0 else raw
    if b"dsh-agent-dock" in rest or b"id: agent-dock" in rest:
        raise ValueError("Harness 接入配置冲突，已保留")
    if enable and start < 0 and raw.strip() and not raw.lstrip().startswith((b"- ", b"#")):
        raise ValueError("不支持的 Harness 配置格式")
    if enable and start < 0 and raw and not raw.endswith(b"\n"):
        raise ValueError("Harness 配置缺少末尾换行，已保留")
    updated = (raw if start >= 0 else raw + ENTRY) if enable else (rest or (None if old.get("created") else b""))
    files, hashes = [], {}
    for name in FILES:
        path = plugin / name
        data = path.read_bytes() if path.exists() else None
        if data is not None and digest(data) != old.get(name):
            raise ValueError("同名 Harness 插件文件已存在或被修改，已保留")
        content = (resources / "dsh-plugin" / name).read_bytes() if enable else None
        if content is not None:
            hashes[name] = digest(content)
        files.append((path, data, content))
    hashes.update(plugin=NAME, created=old.get("created", before is None))
    marker = (mark, previous, json.dumps(hashes, sort_keys=True).encode() if enable else None)
    config = (patch, before, updated)
    return [*files, marker, config] if enable else [marker, config, *files]
