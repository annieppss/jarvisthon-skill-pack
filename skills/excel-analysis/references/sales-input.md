# 판매·환불 CSV 분석 도구

원화 거래 원장에 적용한다. UTF-8 CSV에 `transaction_id,date,channel,type,amount_krw` 헤더가 필요하다. 추가 열은 원문과 동일 중복 비교에 포함된다. 거래일은 `YYYY-MM-DD`, 금액은 정수 원 단위, 판매는 양수 `sale`, 환불은 음수 `refund`다. 테스트의 기간처럼 집계 기간이 제한되면 먼저 분석 범위를 확정한다. 도구는 전달된 파일 전체를 집계한다.

- 동일 키·동일 행은 첫 행을 유지한다. 동일 키의 값이 충돌하면 그 키의 모든 행을 보류한다.
- 결측·잘못된 값은 품질 탭에 기록하고 집계에서 제외한다. 원본 CSV는 보존하며 실제 CSV 줄 번호를 저장한다.
- 순매출은 유효 판매·환불 금액의 합계다. 환불률은 환불 금액 절대값을 판매액으로 나누고 평균 판매액은 판매액을 판매 건수로 나눈다. 비율과 평균은 HALF_UP 방식으로 반올림해 소수 둘째 자리까지 표시한다.
- 전체 입력에서 집계 제외·보류가 있는 경우 분석 요약에 범위를 기록한다. 충돌이 남아 있으면 순매출과 KPI는 잠정값이다.

`analyze-sales.py`는 `analysis_summary.md`와 통합문서 작성용 `analysis-data.json`을 만든다. Python 3.10 이상과 표준 라이브러리가 필요하다.

## XLSX 내보내기

기본은 의존성 없는 Python 도구다.

```sh
python3 "<skill-folder>/scripts/build-workbook.py" "<output>/analysis-data.json" "<output>/analysis.xlsx"
```

서식을 더 풍부하게 하려는 선택 사항으로, Node.js와 `@oai/artifact-tool`이 있으면 다음 명령도 쓸 수 있다. Codex 제공 런타임에서는 마지막 인수로 런타임의 `node_modules` 경로를 전달할 수 있다.

```sh
node "<skill-folder>/scripts/build-workbook.mjs" "<output>/analysis-data.json" "<output>/analysis.xlsx" [node_modules]
```

도구는 교차표와 KPI를 검산 시점의 값으로 기록하고, 저장 후 다시 열어 데이터 셀을 대조한다. 실제 PivotTable, 동적 갱신, 수식 재계산이 요청되면 해당 기능을 지원하는 도구에서 별도로 작성·검증한다. XLSX 내보내기 라이브러리가 없으면 다른 지원 도구로 중간 데이터를 통합문서로 작성하고 다시 열어 확인한다.
