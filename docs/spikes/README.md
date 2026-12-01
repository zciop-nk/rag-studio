# STEP 00 Windows 설치 스파이크 결과

- 측정 환경: Windows-11-10.0.26200-SP0 · 논리 CPU 24 · RAM 31.4GB · 3.12 (uv venv)
- 측정 방법: `scripts/spikes/run_spikes.py` — 후보마다 새 venv에 `uv pip install` 후 스모크 스크립트 실행.
  시간은 실측(벽시계), RAM은 스모크 프로세스 트리의 최대 RSS, 크기는 venv 폴더 합계. 첫 실행이라 모델 다운로드 시간이 스모크 시간에 포함된다.
- 원자료: `results.json`, `licenses.json`. 다시 측정하려면 `uv run --no-project --python 3.12 --with psutil scripts/spikes/run_spikes.py`.

| 후보 | 결과 | 설치(초) | venv 크기(MB) | 스모크(초) | 최대 RAM(MB) | 확인 내용 |
|---|---|---|---|---|---|---|
| core_backend | 통과 | 3.7 | 31.7 | 3.7 | 83.6 | `{"versions": {"fastapi": "0.165.0", "pydantic": "2.14.4", "sqlalchemy": "2.1.9", "alembic": "1.20.1", "psycopg": "3.3.9"}, "wal": "wal"}` |
| pypdf | 통과 | 3.3 | 32.1 | 1.5 | 89.7 | `{"pages": 2, "extract_ms": 20.3}` |
| kiwi | 통과 | 3.7 | 170.1 | 2.0 | 592.9 | `{"load_ms": 683.2, "tokenize_ms": 660.9}` |
| lancedb | 통과 | 28.9 | 415.9 | 2.4 | 209.2 | `{"lance_top5": [42, 4729, 9040, 472, 4734], "numpy_top5": [42, 4729, 9040, 472, 4734], "build_ms": 63.6, "search_ms": 25.6}` |
| sentence_transformers | 통과 | 53.9 | 769.6 | 100.7 | 1242.2 | `{"model": "intfloat/multilingual-e5-small", "dim": 384, "load_s": 85.9, "encode_ms_for_texts": 52.4, "n_texts": 5, "best": 0}` |
| onnx_embed | 통과 | 5.0 | 116.7 | 107.3 | 1091.3 | `{"repo": "Xenova/multilingual-e5-small", "download_s": 102.9, "model_quantized_mb": 112.8, "model_fp32_mb": 448.5, "quantized_encode_ms": 1206.4, "quantized_best": 0, "quantized_cos_vs_pytorch_min": 0.9924, "fp32_encode_` |
| docling | 통과 | 61.7 | 1079.8 | 136.0 | 1089.7 | `{"convert_s": 126.4, "chars": 73}` |

## 라이선스 대조 (패키지 메타데이터 + LICENSE 원문 첫 줄)

| 패키지 | 버전 | 메타데이터 | LICENSE 첫 줄 |
|---|---|---|---|
| alembic | 1.20.1 | MIT | LICENSE: Copyright 2009-2026 Michael Bayer. |
| argon2-cffi | 25.1.0 | MIT | LICENSE: The MIT License (MIT) |
| docling | 2.155.0 | MIT | — |
| docling-core | 2.108.0 | MIT | LICENSE: MIT License |
| docling-ibm-models | 4.0.5 | MIT | LICENSE: MIT License |
| docling-parse | 7.28.0 | MIT | LICENSE: MIT License |
| fastapi | 0.165.0 | MIT | LICENSE: The MIT License (MIT) |
| fpdf2 | 2.9.0 | LGPL-3.0-only | LICENSE: GNU LESSER GENERAL PUBLIC LICENSE |
| httpx | 0.29.0 | BSD-3-Clause | LICENSE.md: Copyright © 2019, [Encode OSS Ltd](https://www.encode.io/). |
| huggingface-hub | 2.5.0 | Apache-2.0 | LICENSE: Apache License |
| kiwipiepy | 0.25.1 | Apache-2.0 | LICENSE.txt: Apache License; NOTICE: kiwipiepy — Python interface for Kiwi |
| kiwipiepy-model | 0.25.0 | Apache-2.0 | LICENSE.txt: Apache License; NOTICE: kiwipiepy — Python interface for Kiwi |
| lancedb | 0.42.1 | Apache Software License | LICENSE: Apache License |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | LICENSE.txt: zlib License; LICENSE: Copyright (c) 2005-2021, NumPy Developers. |
| onnxruntime | 1.32.0 | MIT License | — |
| psycopg | 3.3.9 | LGPL-3.0-only | LICENSE.txt: GNU LESSER GENERAL PUBLIC LICENSE |
| psycopg-binary | 3.3.9 | LGPL-3.0-only | LICENSE.txt: GNU LESSER GENERAL PUBLIC LICENSE |
| pyarrow | 26.0.1 | Apache-2.0 | LICENSE.txt: Apache License; NOTICE.txt: Apache Arrow |
| pydantic | 2.14.4 | MIT | LICENSE: The MIT License (MIT) |
| pypdf | 7.2.0 | BSD-3-Clause | LICENSE: Copyright (c) 2006-2008, Mathieu Fenniak |
| rapidocr | 3.10.0 | Apache-2.0 | LICENSE: Copyright (c) 2021 RapidOCR Authors. All rights reserved. |
| sentence-transformers | 6.3.0 | Apache-2.0 | LICENSE: Apache License; NOTICE.txt: ------------------------------------------------------------------------- |
| sqlalchemy | 2.1.9 | MIT | LICENSE: Copyright 2005-2026 SQLAlchemy authors and contributors <see AUTHORS file>. |
| tokenizers | 0.23.3 | Apache Software License | — |
| torch | 2.15.0 | Apache-2.0 AND Apache-2.0 WITH LLVM-exception AND BSD-2-Clau | LICENSE: Copyright (c) 2015-present libuv project contributors.; LICENSE-MIT.txt: MIT License |
| transformers | 5.24.1 | Apache 2.0 License | LICENSE: Copyright 2018- The Hugging Face team. All rights reserved. |

| 모델 | 모델 카드 license | 확인 시점 revision |
|---|---|---|
| intfloat/multilingual-e5-small | mit | 614241f622f5 |
| Xenova/multilingual-e5-small | None | 761b726dd34f |
| BAAI/bge-m3 | mit | 5617a9f61b02 |
| BAAI/bge-reranker-v2-m3 | apache-2.0 | 953dc6f6f85a |
| ds4sd/docling-models | ['cdla-permissive-2.0', 'apache-2.0'] | 2199320848bb |

## 해석과 결정

- **Windows 설치**: 7개 후보 모두 Windows 11 + Python 3.12(uv)에서 설치·동작했다. 실패 0건. 그래서 대체안으로 바꾼 라이브러리는 없다.
- **Vercel 번들 500MB 판정** (venv 크기 기준, 실제 배포 번들은 STEP 14에서 다시 측정)
  - sentence-transformers(PyTorch) 769.6MB, Docling 1,079.8MB → **초과**. 절대 규칙 9(Vercel에 무거운 모델 금지)를 실측으로 확인했다.
  - ONNX 경량 임베딩: 116.7MB + 양자화 모델 112.8MB → **통과**. 판단은 [ADR 0009](../ADR/0009-vercel-embedding.md)에 있다.
  - LanceDB 415.9MB → Vercel에서는 쓰지 않는다(pgvector 사용, ADR 0002).
- **Docling**: 첫 실행 때 레이아웃 모델을 내려받아 변환에 126초가 걸렸다. 2회차부터의 시간은 STEP 03에서 잰다. 로컬 전용이다.
- **sentence-transformers**: 모델 로딩 85.9초는 첫 다운로드를 포함한다. 문장 5개 인코딩은 52ms였다.
- **bge-m3 CPU 처리 시간**: 이번에는 재지 않았다(모델 2GB 이상). STEP 04에서 잰다.

## 라이선스 판단

- AGPL 패키지는 없다. PyMuPDF는 처음부터 후보에서 뺐다.
- **psycopg / psycopg-binary (LGPL-3.0)**: Postgres 드라이버를 수정 없이 라이브러리로 쓰므로 Studio 사용에는 문제가 없다고 판단했다(법률 검토 아님). 내보내기 패키지(rag_runtime)에는 넣지 않는다.
- **fpdf2 (LGPL-3.0)**: 스파이크와 테스트에서 PDF fixture를 만들 때만 쓴다. 배포본에는 넣지 않는다.
- **Kiwi**: kiwipiepy 0.25.1과 kiwipiepy-model 0.25.0이 메타데이터·LICENSE 원문 모두 Apache-2.0으로 확인됐다. 구버전의 LGPL 우려는 이 버전에 해당하지 않는다.
- **onnxruntime·tokenizers·docling**: dist-info 안에 LICENSE 파일이 없어 메타데이터(MIT·Apache)로만 확인했다. 원문 대조는 미완료다.
- **모델**: multilingual-e5-small(MIT), bge-m3(MIT), bge-reranker-v2-m3(Apache-2.0), docling-models(CDLA-Permissive-2.0·Apache-2.0)는 모델 카드로 확인했다. Xenova ONNX 변환본은 카드에 표기가 없어 **미확인**이다.

## 미검증 (소유자 확인 필요)

- Vercel Python 함수 배포 스파이크(번들 크기·콜드스타트·300초·Postgres/Blob/Queues 연결): Vercel 계정 연결이 필요하다.
- 임베딩 API 후보 비교: 유료 API라 실행 전 비용 승인이 필요하다.
