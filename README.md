# 자비스톤 스킬팩

UX/UI 검수, 상품 상세페이지 제작, 엑셀 분석, 업무 자동화를 위한 독립 스킬 다섯 개다. Claude Code와 Codex 모두 같은 `SKILL.md` 형식으로 읽는다. 각 스킬에는 작업에 필요한 입력, 파일 생성 도구, 결과 확인 절차가 있다.

| 스킬 | 적용 과제 | 기본 산출물 |
|---|---|---|
| [UX/UI 검수](skills/ux-review/SKILL.md) | 화면·요구사항 대조, 접근성, 오류 복구 | `ux_review.md` |
| [상세페이지 제작](skills/product-detail-page/SKILL.md) | 근거 기반 카피, 모바일 상세페이지 | `detail_page.md`, `detail_page.html` |
| [엑셀 분석](skills/excel-analysis/SKILL.md) | 원본 보존, 품질 예외, KPI·피벗형 집계 | `analysis_summary.md`, `analysis.xlsx` |
| [업무 자동화](skills/workflow-automation/SKILL.md) | 요청 분류, 예외 처리, 재실행 미리보기 | `workflow.md`, `tasks.csv`, `run_log.md` |
| [웹 조회·수집](skills/web-data-lookup/SKILL.md) | 시세·수치 조회, 웹 수집→표, 법령·세무 조항 찾기 | 답변 + 출처·기준 시각, `result.csv/xlsx/md` |

## 적용 방법

```sh
./install.sh          # 현재 폴더의 .claude/skills 와 .agents/skills 에 설치 (Claude Code · Codex)
./install.sh user     # 홈 폴더(~/.claude/skills, ~/.agents/skills)에 설치
```

- Claude Code: `.claude/skills/<이름>/SKILL.md`를 자동으로 인식한다. `/이름`으로 호출하거나 요청과 설명이 맞으면 자동 사용된다.
- Codex: `.agents/skills/`를 사용하며 `$ux-review`, `$product-detail-page`, `$excel-analysis`, `$workflow-automation`, `$web-data-lookup`으로 호출한다. `agents/openai.yaml`은 Codex 전용 표시 정보이고 Claude는 무시한다.
- 스킬 로더가 없는 에이전트(행사용 Discord 에이전트 등)에는 [FAST-RULES.md](FAST-RULES.md)를 시스템 프롬프트나 AGENTS.md·CLAUDE.md에 붙여 넣고, 필요하면 해당 `SKILL.md` 경로를 알려 준다.
- 스크립트 호출 예시의 `<이 스킬 폴더>`는 설치된 스킬 폴더의 절대 경로로 바꿔 읽는다.

각 폴더의 Python 도구는 Python 3.10 이상에서 실행된다. XLSX 생성·교차표(`pivot.py`)·표 저장 도구는 모두 표준 라이브러리만 쓰므로 추가 설치가 없다. Node.js 내보내기(`build-workbook.mjs`)는 `@oai/artifact-tool`이 있을 때만 쓰는 선택 사항이다. 렌더링, 네이티브 PivotTable, 연결 서비스 작업은 해당 기능과 권한이 있는 도구에서 수행한다. 스킬 등록으로 서비스 권한이 부여되지는 않는다.

## 원본에서 보완한 부분

| 스킬 | 원본에서 확인한 실행 공백 | 보완 |
|---|---|---|
| UX/UI 검수 | 대비 실측, 결함 중복 제거와 요구사항 통계를 에이전트가 수동으로 계산 | 구조화된 근거를 검증하고 대비·판정표·재검수 보고서를 생성 |
| 상세페이지 제작 | 상품 사실과 카피의 매핑을 실제 산출물로 만들 방법이 필요 | 근거 ID를 확인하고 검토된 콘텐츠로 오프라인 MD·HTML 생성 |
| 엑셀 분석 | 동일 중복, 키 충돌, 결측, 분모 0에 대한 예시가 있으나 재현 가능한 파일 생성기가 없음 | 원장 정제, 원본 줄 추적, 독립 SQL 대사, XLSX 생성·재열기 연결 |
| 업무 자동화 | 승인·재시도 규칙이 서술형으로만 정의됨 | 로컬 dry-run에서 업무 CSV, 예외, 이전 성공·쓰기 결과 불명 상태를 재현 |

## 가상 테스트

`tests/fixtures/`에는 원본의 가상 입력을 옮겼다. 대조군과 기대 결과는 테스트 코드에서 관리한다.

```sh
python3 tests/run-tests.py
```

XLSX 재열기와 실제 브라우저 검사까지 실행할 때는 해당 도구가 설치된 `node_modules` 경로를 전달한다. `--output`을 지정하면 가상 산출물을 보관한다. 기본 실행은 임시 폴더를 사용하고 선택 도구의 생략을 로그에 표시한다.

```sh
python3 tests/run-tests.py --node /path/to/node \
  --artifact-node-modules /path/to/node_modules \
  --browser-node-modules /path/to/node_modules \
  --output /path/to/sample-output
```

실행 결과는 [가상 테스트 기록](TEST-RESULTS.md)에서 확인할 수 있다.
