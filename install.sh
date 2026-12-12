#!/bin/sh
# 스킬 5개를 Claude Code / Codex 양쪽 스킬 폴더에 복사한다.
# 사용법: ./install.sh [project|user]   (기본 project: 현재 폴더, user: 홈 폴더)
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
SCOPE="${1:-project}"
if [ "$SCOPE" = "user" ]; then BASE="$HOME"; else BASE="$PWD"; fi
for DEST in "$BASE/.claude/skills" "$BASE/.agents/skills"; do
  mkdir -p "$DEST"
  for S in "$HERE"/skills/*/; do
    NAME="$(basename "$S")"
    rm -rf "$DEST/$NAME"
    cp -R "$S" "$DEST/$NAME"
  done
  echo "설치: $DEST"
done
# 스킬이 서로의 스크립트를 찾는 경로(web-data-lookup -> excel-analysis)는 형제 폴더라 그대로 유지된다.
echo "완료. 스킬 로더가 없는 에이전트는 FAST-RULES.md 내용을 시스템 프롬프트·AGENTS.md·CLAUDE.md에 붙여 넣으세요."
