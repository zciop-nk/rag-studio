"""공개 E5 모델의 설치된 리비전·실제 CPU 추론·색인·재사용 및 검색 품질 smoke.

합성 문장 6개/질문 6개만 사용한다. 리더보드 점수나 사용자 PC 성능 보증이 아니다.
"""

from __future__ import annotations

import argparse
import json
import tempfile
import time
from pathlib import Path

import numpy as np

from rag_studio.application import model_library, pipelines
from rag_studio.domain.schemas import PipelineSpec
from rag_studio.runtime import engine
from rag_studio.runtime.dense import VectorIndex
from rag_studio.runtime.incremental import PassageReuse

PASSAGES = [
    "직원은 매년 15일의 연차 유급휴가를 받는다.",
    "출장 숙박비는 1박 12만 원까지 영수증으로 정산한다.",
    "분실한 출입 카드는 보안팀에 즉시 신고한다.",
    "제품의 보증기간은 구매일로부터 2년이다.",
    "The printer accepts A4 and Letter paper.",
    "The backup server copies files every night at midnight.",
]
QUESTIONS = [
    "유급 휴가를 얼마나 쓸 수 있나요?",
    "업무 여행에서 호텔 비용은 얼마나 지원하나요?",
    "사원증을 잃어버리면 어떻게 해야 하나요?",
    "구입한 물건의 무상 보증은 몇 년인가요?",
    "What sizes of paper are supported?",
    "When are the files backed up?",
]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    report = {"status": "failed", "scope": "synthetic_smoke", "questions": len(QUESTIONS)}
    try:
        with tempfile.TemporaryDirectory(prefix="rs-real-model-") as temp:
            root = Path(temp)
            start = time.perf_counter()
            manifest = model_library.download(root)
            assert model_library.installed(root, verify=True) == manifest
            pipelines.configure_models(root)
            model = pipelines.embedder_factory(model_library.MODEL)
            report.update(
                model_id=model.model_id,
                revision=model.revision,
                install_and_load_s=round(time.perf_counter() - start, 3),
                license=manifest.get("license"),
            )
            ids = [f"d{i}" for i in range(len(PASSAGES))]
            rows = [engine.ChunkRecord(cid, text) for cid, text in zip(ids, PASSAGES, strict=True)]
            spec = PipelineSpec.model_validate(pipelines.guided_template(model_library.MODEL))
            art = engine.build_offline(spec, rows, pipelines.embedder_factory)
            dense = art.dense["dense_idx"]
            assert dense.matrix.shape == (len(PASSAGES), 384) and np.isfinite(dense.matrix).all()
            scores = []
            for cid, question in zip(ids, QUESTIONS, strict=True):
                start = time.perf_counter()
                candidates, _, _ = engine.run_online(spec, art, question, pipelines.embedder_factory)
                ranking = [c.chunk_id for c in candidates]
                dense_rank = [d for d, _ in dense.search(question, model, k=len(ids))]
                assert len(ranking) == len(set(ranking)) and len(dense_rank) == len(ids)
                scores.append(
                    {
                        "question": question,
                        "gold": cid,
                        "hybrid_rank": ranking.index(cid) + 1 if cid in ranking else None,
                        "dense_rank": dense_rank.index(cid) + 1,
                        "elapsed_ms": round((time.perf_counter() - start) * 1000, 3),
                    }
                )
            updated = [*PASSAGES[:-1], "The backup server copies files every morning at six."]
            reuse = PassageReuse(model, set(updated))
            reuse.seed(dense, dict(zip(ids, PASSAGES, strict=True)))
            changed = VectorIndex.build(ids, updated, reuse)
            full = VectorIndex.build(ids, updated, model)
            assert reuse.reused == 5 and reuse.embedded == 1
            report["incremental_max_abs_diff"] = float(np.max(np.abs(changed.matrix - full.matrix)))
            assert np.allclose(changed.matrix, full.matrix, atol=1e-4)
            for question in QUESTIONS:
                assert [d for d, _ in changed.search(question, model)] == [d for d, _ in full.search(question, model)]
            # 합성 대량 자료에서 초기 전체 색인과 변경분 색인의 비용을 직접 비교한다.
            bulk = [f"Document {i}: equipment maintenance record number {i}." for i in range(256)]
            bulk_ids = [f"bulk-{i}" for i in range(len(bulk))]
            start = time.perf_counter()
            bulk_old = VectorIndex.build(bulk_ids, bulk, model)
            initial_s = time.perf_counter() - start
            bulk_new = [*bulk[:-8], *[f"{t} Updated." for t in bulk[-8:]]]
            bulk_reuse = PassageReuse(model, set(bulk_new))
            start = time.perf_counter()
            bulk_reuse.seed(bulk_old, dict(zip(bulk_ids, bulk, strict=True)))
            bulk_changed = VectorIndex.build(bulk_ids, bulk_new, bulk_reuse)
            incremental_s = time.perf_counter() - start
            start = time.perf_counter()
            bulk_full = VectorIndex.build(bulk_ids, bulk_new, model)
            full_s = time.perf_counter() - start
            assert bulk_reuse.reused == 248 and bulk_reuse.embedded == 8
            assert np.allclose(bulk_changed.matrix, bulk_full.matrix, atol=1e-4)
            report["bulk_synthetic"] = {
                "passages": len(bulk),
                "initial_seconds": round(initial_s, 3),
                "incremental_seconds": round(incremental_s, 3),
                "full_reindex_seconds": round(full_s, 3),
                "reused": bulk_reuse.reused,
                "embedded": bulk_reuse.embedded,
                "max_abs_diff": float(np.max(np.abs(bulk_changed.matrix - bulk_full.matrix))),
            }
            report.update(
                status="passed",
                per_question=scores,
                dense_hit_at_1=sum(x["dense_rank"] == 1 for x in scores) / len(scores),
                hybrid_hit_at_1=sum(x["hybrid_rank"] == 1 for x in scores) / len(scores),
                incremental=reuse.stats(),
            )
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
