"""Prepare all five skills, keep old directories outside search paths and roll back on error."""
import argparse
import filecmp
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ("excel-analysis", "product-detail-page", "ux-review", "web-data-lookup", "workflow-automation")


def verify(source, copy):
    for path in source.rglob("*"):
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc" and path.name != ".DS_Store":
            dest = copy / path.relative_to(source)
            if not dest.is_file() or not filecmp.cmp(path, dest, shallow=False):
                raise OSError(f"복사 확인 실패: {dest}")


def install(base, tools):
    base = base.resolve()
    roots = [base / tool / "skills" for tool in tools]
    backups = base / ".jarvisthon-backups"
    for directory in [backups, *roots]:
        if directory.resolve() != directory:
            raise ValueError(f"설치 대상의 심볼릭 링크를 확인하세요: {directory}")
    for name in SKILLS:
        src = ROOT / "skills" / name
        if src.is_symlink() or any(p.is_symlink() for p in src.rglob("*")):
            raise ValueError(f"스킬 원본의 심볼릭 링크를 확인하세요: {src}")
        if not (src / "SKILL.md").is_file() or not (src / "agents/openai.yaml").is_file():
            raise ValueError(f"필수 파일 누락: {name}")
        for directory in roots:
            target = directory / name
            if target.is_symlink() or (target.exists() and not target.is_dir()):
                raise ValueError(f"일반 폴더가 아닌 설치 대상: {target}")

    # Stage outside both skill search paths. Renames on a different filesystem fail safely.
    with tempfile.TemporaryDirectory(prefix=".jarvisthon-stage-", dir=base) as tmp:
        stage = Path(tmp)
        plan = []
        for directory in roots:
            for name in SKILLS:
                source = ROOT / "skills" / name
                ready = stage / directory.parent.name / name
                shutil.copytree(source, ready, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))
                verify(source, ready)
                plan.append((ready, directory / name))
        for directory in roots:
            directory.mkdir(parents=True, exist_ok=True)
        backup = None
        if any(target.exists() for _, target in plan):
            backups.mkdir(mode=0o700, exist_ok=True)
            backup = Path(tempfile.mkdtemp(prefix=datetime.now().strftime("%Y%m%d-%H%M%S-"), dir=backups))
            print(f"기존 설치 백업: {backup}", flush=True)
        changed = []
        try:
            for ready, target in plan:
                old = None
                if target.exists():
                    old = backup / target.relative_to(base)
                    old.parent.mkdir(parents=True, exist_ok=True)
                    target.rename(old)
                changed.append((ready, target, old))
                ready.rename(target)
                verify(ROOT / "skills" / target.name, target)
        except BaseException:
            failures = []
            for ready, target, old in reversed(changed):
                try:
                    if not ready.exists():
                        target.rename(ready)
                    if old is not None:
                        old.rename(target)
                except OSError as exc:
                    failures.append(str(exc))
            if failures:
                raise OSError(f"복구 확인 필요 ({backup}): {failures}")
            raise
    for directory in roots:
        print(f"설치 및 대조 완료: {directory}")


def main():
    p = argparse.ArgumentParser(description="자비스톤 스킬을 설치하고 기존 폴더를 백업합니다.", allow_abbrev=False)
    p.add_argument("scope", choices=("project", "user"), default="project", nargs="?")
    only = p.add_mutually_exclusive_group()
    only.add_argument("--codex-only", action="store_true")
    only.add_argument("--claude-only", action="store_true")
    args = p.parse_args()
    tools = [".agents"] if args.codex_only else [".claude"] if args.claude_only else [".agents", ".claude"]
    try:
        install(Path.home() if args.scope == "user" else Path.cwd(), tools)
    except (OSError, ValueError) as exc:
        p.exit(2, f"설치 실패: {exc}\n")


if __name__ == "__main__":
    main()
