# ADR 0004 · PipelineSpec 단일 원천과 config hash

- 상태: 채택 (2026-12-01, STEP 00)
- 근거: PLAN.md PART 11 'UI = 엔진 = 내보내기', CLAUDE.md 절대 규칙 3

## 결정
- Builder가 저장하는 JSON(`PipelineSpec`, schema_version 1)이 엔진 입력이고, 내보내기 패키지에도 같은 파일이 들어간다.
- 구조: `nodes[{id,type,params}]`, `edges[[from,to]]`, `lanes{offline,online}`.
- 검증: 노드 ID 중복·없는 노드 간선·자기 간선·레인 중복·순환을 모델 단계에서 거부한다.
- `config_hash(lane)`: 키·노드·간선을 정렬한 정규화 JSON의 SHA-256. offline 레인 hash가 바뀌면 재색인이 필요하다.
- schema_version이 오르면 변환 함수 + 왕복 테스트를 함께 추가한다.

## 결과
- 계약 테스트: 순서 무관 hash, 온라인 파라미터 변경 시 offline hash 불변, 순환·잘못된 그래프 거부, 위상 정렬.
- 노드 레지스트리(파라미터 JSON Schema·포트 타입)는 STEP 04에서 이 모델 위에 만든다.
