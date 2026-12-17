"""Byte-preserving edits for the five approved perfetto.rc identities."""

import re

PERFETTO_RC_PATH = "/system/etc/init/perfetto.rc"


def patch_perfetto_rc(content: bytes) -> bytes:
    """Change only the five approved identity tokens; accept already-root input.

    Missing or duplicate target directives raise ValueError rather than guessing.
    All other bytes, including groups, comments and line endings, are untouched.
    """
    rules = {
        "traced user": (b"traced", re.compile(rb"^([ \t]+user[ \t]+)(nobody|root)([ \t]*(?:#.*)?(?:\r?\n)?)$")),
        "traced group": (b"traced", re.compile(rb"^([ \t]+group[ \t]+)(nobody|root)((?:[ \t][^\r\n]*)?(?:\r?\n)?)$")),
        "traced_probes user": (b"traced_probes", re.compile(rb"^([ \t]+user[ \t]+)(nobody|root)([ \t]*(?:#.*)?(?:\r?\n)?)$")),
        "traced_probes group": (b"traced_probes", re.compile(rb"^([ \t]+group[ \t]+)(nobody|root)((?:[ \t][^\r\n]*)?(?:\r?\n)?)$")),
        "traced_probes onrestart": (b"traced_probes", re.compile(rb"^([ \t]+onrestart[ \t]+exec_background[ \t]+-[ \t]+)(nobody|root)([ \t]+shell[ \t]+--[ \t]+/system/bin/traced_probes[ \t]+--cleanup-after-crash[ \t]*(?:#.*)?(?:\r?\n)?)$")),
    }
    counts = dict.fromkeys(rules, 0)
    service = None
    lines = []
    for line in content.splitlines(keepends=True):
        if line and line[:1] not in (b" ", b"\t", b"\r", b"\n", b"#"):
            header = re.match(rb"service[ \t]+([^ \t\r\n]+)[ \t]+", line)
            service = header.group(1) if header else None
        for name, (target_service, pattern) in rules.items():
            if service == target_service:
                match = pattern.fullmatch(line)
                if match:
                    counts[name] += 1
                    line = line[:match.start(2)] + b"root" + line[match.end(2):]
                    break
        lines.append(line)
    invalid = {name: count for name, count in counts.items() if count != 1}
    if invalid:
        raise ValueError(f"expected exactly one of each approved directive; observed {invalid}")
    return b"".join(lines)
