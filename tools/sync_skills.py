"""将 Codex 的共享 Skill 资源同步到 Claude；--check 仅检查差异。"""

import argparse
import os
from pathlib import Path


SKILLS = ("generate-case", "debug-case")
CACHES = {"__pycache__", ".cache", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".uv-cache"}


def is_link(path):
    return path.is_symlink() or path.is_junction()


def reject_links(path, root):
    """检查路径本身及仓库内的父目录，避免读写链接指向的内容。"""
    for part in (path, *path.parents):
        if is_link(part):
            raise ValueError(f"不跟随链接：{part}")
        if part == root:
            break


def managed_files(directory, root):
    """只收集 SKILL.md、references/**/*.md 和 scripts/*.py。"""
    reject_links(directory, root)
    files = {}

    def add(path):
        reject_links(path, root)
        if path.is_file():
            files[path.relative_to(directory)] = path

    add(directory / "SKILL.md")
    references = directory / "references"
    reject_links(references, root)
    if references.is_dir():
        for current, directories, names in os.walk(references, followlinks=False):
            current = Path(current)
            directories[:] = sorted(
                name for name in directories
                if name not in CACHES and not is_link(current / name)
            )
            for name in sorted(names):
                if name.endswith(".md"):
                    add(current / name)
    scripts = directory / "scripts"
    reject_links(scripts, root)
    if scripts.is_dir():
        for path in sorted(scripts.iterdir()):
            if path.suffix == ".py":
                add(path)
    return files


def sync(root, check=False):
    plans = []
    # 先检查所有来源和目标路径，再执行写入，避免遇到链接或缺失入口后部分同步。
    for name in SKILLS:
        source = root / ".agents" / "skills" / name
        target = root / ".claude" / "skills" / name
        sources = managed_files(source, root)
        targets = managed_files(target, root)
        if Path("SKILL.md") not in sources:
            raise ValueError(f"缺少来源入口：{source / 'SKILL.md'}")
        desired = {relative: path.read_bytes() for relative, path in sources.items()}
        for relative in desired:
            reject_links(target / relative, root)
            if (target / relative).is_dir():
                raise ValueError(f"目标应为文件：{target / relative}")
        plans.append((target, desired, targets))

    different = False
    stale = False
    for target, desired, targets in plans:
        for relative, content in sorted(desired.items()):
            destination = target / relative
            if relative in targets and targets[relative].read_bytes() == content:
                continue
            different = True
            if check:
                print(f"不同或缺失：{destination.relative_to(root)}")
            else:
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(content)
                print(f"已同步：{destination.relative_to(root)}")
        for relative in sorted(targets.keys() - desired.keys()):
            stale = True
            print(f"多余受管文件，请人工清理：{(target / relative).relative_to(root)}")
    return int(stale or (check and different))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="只比较，不写入任何文件")
    args = parser.parse_args()
    try:
        return sync(Path(__file__).resolve().parents[1], args.check)
    except (OSError, ValueError) as error:
        parser.exit(1, f"同步失败：{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
