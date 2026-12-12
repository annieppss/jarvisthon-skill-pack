# UX 검수 보고서 입력

검수 결과를 Markdown 파일로 작성할 때 사용한다. JSON의 `scope`에 `target`, `goal`, `method` 문자열을 제공한다. 각 `requirements` 항목에는 아래 값을 넣는다.

| 필드 | 값 |
|---|---|
| `id`, `requirement` | 고유 요구사항 ID, 기대 규칙 |
| `location`, `evidence` | 화면 ID·요소·상태, 직접 관찰한 내용 또는 확인 제한 |
| `required` | 필수이면 `true`(기본값), 선택이면 `false` |
| `status` | `PASS`, `FAIL`, `UNVERIFIED`, `N/A` |
| `contrast` | 색으로 산정하는 경우 `status` 대신 `foreground`, `background`(6자리 `#RRGGBB`), `minimum`(기본 4.5) |
| `issue` | 실패 항목의 결함 정보 `id`, `severity`(P0~P3), `impact`, `fix`, `retest` |
| `followup` | `UNVERIFIED`를 확인할 구체적인 방법 |

중복 결함을 합칠 때 동일한 `issue`를 사용한다. 보고서에서 해당 요구사항과 위치를 모두 연결한다. `contrast`로 판정할 경우 예상 대비 미달에 대한 `issue`를 함께 준비할 수 있다. 도구는 원시 비율로 판정하고 2자리 표시 때문에 경계값이 같아 보이는 경우 자릿수를 늘린다.

관찰 근거와 판단은 검수자가 제공한다. 자동 대비 계산의 검증 범위는 입력한 전경·배경 색상 쌍이다.
