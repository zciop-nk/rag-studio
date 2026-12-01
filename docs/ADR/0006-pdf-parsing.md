# ADR 0006 · PDF 파싱: pypdf 기본 + Docling(레이아웃·OCR), PyMuPDF 제외

- 상태: 채택 (2026-12-01, STEP 00)
- 근거: PLAN.md PART 10, STEP 00 스파이크

## 결정
- 기본 텍스트 추출: pypdf(순수 Python, 가볍다).
- 2단·표·스캔 PDF: Docling 어댑터(레이아웃 분석·OCR). 로컬 전용(`local_only=True`) — Docling은 PyTorch 등 대형 의존성을 끌어와 Vercel 함수에 넣지 않는다(절대 규칙 9).
- PyMuPDF: AGPL-3.0이라 내보내기 배포 의무 위험 → 제외.

## 결과
- 스파이크 결과(설치 시간·크기·변환 시간)는 docs/spikes/README.md.
- OCR 품질 미달이면 경고 표시로 출시하고 개선은 STEP 15(TASKS.md STEP 03 '실패 시').
