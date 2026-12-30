"""Build properties required by dynamic device preparation."""

import re

BUILD_PROP_PATH = "/system/build.prop"
BUILD_PROPERTIES = {
    "ro.config.anim_jank_threshold": "33",
    "ro.logsystem.usertype": "1",
}
PERSIST_PROPERTY = "persist.sys.pg_usb_debug"
XML_CONFIG_PATH = "/data/system/hiview/logsizecheck_config.xml"
EXPECTED_PROPERTIES = {PERSIST_PROPERTY: "true", **BUILD_PROPERTIES}


def patch_build_prop(content: bytes) -> bytes:
    """Update all existing active definitions or append missing properties.

    Preserve unrelated bytes and the newline style of every existing line.
    """
    lines = content.splitlines(keepends=True)
    newline = next((b"\r\n" if line.endswith(b"\r\n") else b"\n"
                    for line in lines if line.endswith(b"\n")), b"\n")
    for key, value in BUILD_PROPERTIES.items():
        pattern = re.compile(rb"^([ \t]*" + re.escape(key.encode()) + rb"[ \t]*=[ \t]*)([^\r\n]*)(\r?\n)?$")
        found = False
        for index, line in enumerate(lines):
            match = pattern.fullmatch(line)
            if match:
                found = True
                previous = match.group(2)
                trailing = previous[len(previous.rstrip(b" \t")):]
                lines[index] = match.group(1) + value.encode() + trailing + (match.group(3) or b"")
        if not found:
            if lines and not lines[-1].endswith(b"\n"):
                lines[-1] += newline
            lines.append(key.encode() + b"=" + value.encode() + newline)
    return b"".join(lines)
