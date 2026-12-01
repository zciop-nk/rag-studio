# ADR 0009 · Vercel 모드 임베딩: 경량 ONNX(양자화 multilingual-e5-small) 잠정 채택

- 상태: **잠정 채택** (2026-12-01, STEP 00) — 후보 ②(임베딩 API) 비교와 Vercel 실배포 측정 후 확정
- 근거: PLAN.md PART 11 'Vercel 배포', docs/spikes/README.md

## 맥락
Vercel Hobby Python 함수는 번들 500MB(압축 해제)·메모리 2GB다. PyTorch 기반 sentence-transformers는 넣을 수 없다. 질의 임베딩은 색인과 같은 모델이어야 한다.

## 후보와 실측 (Windows, Python 3.12, 2026-12-01)

| 후보 | 크기 | 품질(로컬 PyTorch 대비) | 비용 | 상태 |
|---|---|---|---|---|
| ① 경량 ONNX — `Xenova/multilingual-e5-small` 양자화 | 라이브러리 venv 116.7MB + 모델 112.8MB ≈ **230MB** (< 500MB) | 코사인 최소 **0.9924**, 같은 질문에서 같은 1위 문단 | 0원, 외부 전송 없음 | 측정 완료 |
| ① 경량 ONNX — 같은 모델 fp32 | 116.7MB + 448.5MB ≈ 565MB (**초과**) | 코사인 1.0000 | 0원 | 번들 초과로 제외 |
| 참고: PyTorch sentence-transformers | venv 769.6MB (**초과**) | 기준 | 0원 | Vercel 불가 |
| ② 임베딩 API | 번들 영향 작음 | **미측정** | 유료·외부 전송 | 실행 전 소유자 비용 승인 필요 |

ONNX 인코딩 시간(1,206ms)은 세션 생성 포함 값이다. 콜드스타트·웜 지연은 Vercel 실배포에서 다시 잰다.

## 결정 (잠정)
- Vercel 모드 기본 임베더 = `onnx.e5_small_q8`(양자화 multilingual-e5-small, 384차원, onnxruntime + tokenizers, PyTorch 없음).
- 로컬에서도 같은 ONNX 임베더를 선택할 수 있게 해, **로컬에서 만든 색인을 Vercel에서 그대로 질의**할 수 있게 한다(권장 경로). 로컬 bge-m3 색인은 Vercel에서 BM25만 쓰거나 재색인해야 한다.
- 모델 파일은 저장소에 커밋하지 않는다(절대 규칙 8). 배포 시 내려받거나 Blob에서 읽는 방식은 STEP 14에서 정한다.
- 임베딩 API 어댑터는 `paid=True`로 만들고 Budget 검사·실행 전 확인을 거친다. 기본 비활성.

## 확정 전 남은 일
1. 후보 ② 비교 — 유료 API 실행이라 소유자 승인 필요(docs/progress.md).
2. Vercel 실배포에서 번들 크기·콜드스타트·메모리 측정 — 소유자 Vercel 계정 연결 필요.
3. `Xenova/multilingual-e5-small` 모델 카드에 라이선스 표기가 없다. 원본 `intfloat/multilingual-e5-small`은 MIT. 직접 ONNX로 변환해 출처를 명확히 하는 방안을 STEP 04에서 검토한다.
4. 한국어 평가셋(도메인 A)에서 e5-small vs bge-m3 검색 품질 차이 실측 — STEP 06 이후.
