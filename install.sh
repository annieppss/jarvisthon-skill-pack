#!/bin/sh
# 기본은 현재 프로젝트, user는 사용자 전체에 적용한다.
set -eu
HERE="$(CDPATH= cd -P "$(dirname "$0")" && pwd)"
exec python3 -B "$HERE/scripts/install.py" "$@"
