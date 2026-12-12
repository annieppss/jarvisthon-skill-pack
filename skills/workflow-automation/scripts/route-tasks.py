#!/usr/bin/env python3
"""Route normalized request events and write a local dry-run plan."""

import argparse
import csv
import html
import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo


TASK_FIELDS = ("source_id", "task_title", "owner", "due_date", "priority", "status", "idempotency_key")
HISTORY_ACTIONS = {"SUCCEEDED": "SKIP_SUCCEEDED", "UNKNOWN": "VERIFY_BEFORE_RETRY"}


def iso_date(value):
    if not isinstance(value, str):
        raise ValueError("날짜 누락")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise ValueError("날짜 형식 오류 (YYYY-MM-DD 필요)") from None
    if parsed.isoformat() != value:
        raise ValueError("날짜 형식 오류 (YYYY-MM-DD 필요)")
    return parsed


def present_text(value):
    return isinstance(value, str) and bool(value.strip())


def validate(config):
    date_value = iso_date(config["run_date"])
    timezone = ZoneInfo(config["timezone"])
    owners = config["owners"]
    non_task_types = config["non_task_types"]
    history = config.get("history", {})
    events = config["events"]
    if not isinstance(owners, dict) or any(
        not present_text(key) or not present_text(value) for key, value in owners.items()
    ):
        raise ValueError("owners에 유형과 담당 팀을 입력하세요.")
    if not isinstance(non_task_types, list) or any(not present_text(item) for item in non_task_types):
        raise ValueError("non_task_types에 제외할 유형 목록을 입력하세요.")
    if set(owners).intersection(non_task_types):
        raise ValueError("담당 매핑과 비업무 설정에 같은 유형이 있습니다.")
    if not isinstance(history, dict) or any(status not in HISTORY_ACTIONS for status in history.values()):
        raise ValueError("이력에 SUCCEEDED 또는 UNKNOWN만 입력하세요.")
    if not isinstance(events, list) or any(not isinstance(event, dict) for event in events):
        raise ValueError("events는 객체의 목록이어야 합니다.")
    return date_value, timezone


def assign_priority(due_date, run_date):
    days = (due_date - run_date).days
    if days < 0:
        return "OVERDUE"
    return "HIGH" if days <= 1 else "NORMAL"


def decide(event, conflicting, seen, owners, excluded_types, run_date):
    source_id = event.get("id")
    if not present_text(source_id):
        return "HOLD", "입력 ID 누락", None
    if source_id in conflicting:
        return "HOLD", "동일 ID의 내용 충돌", None
    if source_id in seen:
        return "EXCLUDED", "동일 입력 중복", None
    seen.add(source_id)
    kind = event.get("type")
    if not present_text(kind):
        return "HOLD", "업무 유형 누락", None
    if kind in excluded_types:
        return "EXCLUDED", "비업무 유형", None
    if not present_text(event.get("request")):
        return "HOLD", "업무 내용 누락", None
    if kind not in owners:
        return "HOLD", "담당 팀 매핑 없음", None
    try:
        due = iso_date(event.get("due"))
    except ValueError as error:
        return "HOLD", str(error), None
    key = f"{source_id}:task"
    task = (source_id, event["request"], owners[kind], due.isoformat(), assign_priority(due, run_date), "READY", key)
    return "PROCESSED", "업무 생성", task


def route(config):
    run_date, timezone = validate(config)
    events = config["events"]
    event_versions = defaultdict(set)
    for event in events:
        source_id = event.get("id")
        if present_text(source_id):
            event_versions[source_id].add(json.dumps(event, sort_keys=True, ensure_ascii=False))
    conflicting = {source_id for source_id, versions in event_versions.items() if len(versions) > 1}
    excluded_types = set(config["non_task_types"])
    history = config.get("history", {})
    tasks, log_rows, seen = [], [], set()
    for row, event in enumerate(events, start=1):
        status, reason, task = decide(event, conflicting, seen, config["owners"], excluded_types, run_date)
        action = "—"
        if task:
            action = HISTORY_ACTIONS.get(history.get(task[-1]), "PREVIEW_ONLY")
            # Keep the original CSV schema and the stable task key across retries.
            csv_status = "READY" if action == "PREVIEW_ONLY" else action
            tasks.append((*task[:-2], csv_status, task[-1]))
        log_rows.append((row, status, reason, action))
    return run_date, timezone, tasks, log_rows


def spreadsheet_text(value):
    unsafe_initial = value.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠"))
    if unsafe_initial or value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


def cell(value):
    return html.escape(str(value), quote=False).replace("|", r"\|").replace("\n", "<br>")


def render_workflow(config, run_date, timezone):
    lines = [
        "# 업무 추출 워크플로", "",
        "- 모드 dry-run", f"- 기준 날짜 {run_date.isoformat()} ({timezone.key})",
        "- 트리거 수동 실행", "- 외부 요청 및 변경 0건",
        "", "## 업무 유형별 담당", "", "| 유형 | 담당 |", "|---|---|",
    ]
    lines.extend(f"| {cell(kind)} | {cell(owner)} |" for kind, owner in config["owners"].items())
    lines.extend([
        "", "## 판단 규칙", "", "| 조건 | 결과 |", "|---|---|",
        f"| 비업무 유형 ({cell(', '.join(config['non_task_types']) or '없음')}) | 제외 |",
        "| 같은 ID에 내용이 다른 이벤트 | 동일 ID 전체 보류 |",
        "| 완전히 동일한 이벤트 반복 | 최초 입력 이후 제외 |",
        "| 기한·분류·업무 내용·ID의 확인 필요 | 보류 및 담당자 확인 |",
        "| 과거 / 오늘~내일 / 이후 기한 | OVERDUE / HIGH / NORMAL |",
        "| 이전 외부 작업 성공 / 결과 미확인 / 신규 | 건너뜀 / 조회 우선 / 미리보기 |",
        "", "보류 건은 입력 담당자가 원인 확인 후 정정된 입력으로 다시 실행한다.",
    ])
    return "\n".join(lines) + "\n"


def render_log(log_rows):
    totals = Counter(row[1] for row in log_rows)
    lines = [
        "# Dry-run 실행 로그", "",
        f"- 입력 {len(log_rows)}건 / 처리 {totals['PROCESSED']}건 / 제외 {totals['EXCLUDED']}건 / 보류 {totals['HOLD']}건",
        "- 외부 요청 및 변경 0건",
        "", "| 입력 순번 | 처리 상태 | 사유 | 외부 작업 계획 |",
        "|---:|---|---|---|",
    ]
    lines.extend("| " + " | ".join(map(cell, row)) + " |" for row in log_rows)
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    try:
        config = json.loads(args.input.read_text(encoding="utf-8-sig"))
        run_date, timezone, tasks, log_rows = route(config)
        destinations = [args.output_dir / name for name in ("tasks.csv", "workflow.md", "run_log.md")]
        if args.input.resolve() in [path.resolve() for path in destinations]:
            raise ValueError("결과 경로가 원본을 덮어씁니다.")
        args.output_dir.mkdir(parents=True, exist_ok=True)
        with destinations[0].open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(TASK_FIELDS)
            writer.writerows(tuple(map(spreadsheet_text, row)) for row in tasks)
        destinations[1].write_text(render_workflow(config, run_date, timezone), encoding="utf-8")
        destinations[2].write_text(render_log(log_rows), encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"업무 분류 실패: {error}\n")


if __name__ == "__main__":
    main()
