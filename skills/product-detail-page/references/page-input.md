# 상세페이지 렌더링 입력

확인 사실과 카피를 검토한 뒤 UTF-8 JSON으로 전달한다. 이 렌더러는 검토된 입력으로 Markdown·HTML을 작성한다. 카피가 근거에서 도출되는지는 입력을 준비할 때 확인한다.

| 키 | 값 |
|---|---|
| `product_name`, `category`, `audience` | 상품명, 유형, 타깃 |
| `facts` | `id`, `label`, `value`, 필요 시 `group`(`spec` 기본, `care`, `terms`)을 가진 목록 |
| `sections` | `title`, `copy`, `fact_ids`와 선택 `visual`을 가진 검토된 카피 목록 |
| `unknown` | 상품 또는 판매 조건 중 확인이 필요한 항목 문자열 목록 |
| `reviewed_for_publication` | 판매에 필요한 사항을 모두 확인했을 때만 `true`. 기본값은 `false` |
| `image` | 선택. JSON 파일 기준 상대 `path`와 `alt`. PNG, JPEG, WebP, GIF 지원 |
| `purchase_url` | 선택. 확인된 HTTPS 구매 페이지 주소 |

미확인 광고 문구를 `facts`나 `sections`에 넣지 않는다. 필요한 경우 파일 외 검수 답변에 주장별 제외 근거를 남긴다. JSON의 이미지 파일은 입력 폴더 내부에 두며 HTML에 포함된다. 판매조건 확인 전에는 구매 주소를 제공해도 페이지에서 예시 CTA가 표시된다.

기본 출력은 `detail_page.md`와 `detail_page.html`이다. 하나만 제출할 때는 `--format md` 또는 `--format html`을 사용한다. 별도 PNG를 요청받은 경우 브라우저로 렌더링해 지정 픽셀로 저장하고 실제 크기를 확인한다.
