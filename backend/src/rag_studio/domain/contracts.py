"""계약 JSON Schema 내보내기. `uv run python -m rag_studio.domain.contracts` 로 docs/contracts/ 를 갱신한다.

계약 테스트가 파일과 모델의 일치를 검사하므로, 스키마를 바꾸면 이 명령을 실행해 함께 커밋한다.
"""

from __future__ import annotations

import json
from pathlib import Path

from .schemas import CONTRACT_MODELS

CONTRACT_DIR = Path(__file__).resolve().parents[4] / "docs" / "contracts"


def render(name: str) -> str:
    schema = CONTRACT_MODELS[name].model_json_schema()
    return json.dumps(schema, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def write_all(target: Path = CONTRACT_DIR) -> list[Path]:
    target.mkdir(parents=True, exist_ok=True)
    out = []
    for name in CONTRACT_MODELS:
        p = target / f"{name}.schema.json"
        p.write_text(render(name), encoding="utf-8", newline="\n")
        out.append(p)
    return out


if __name__ == "__main__":
    for p in write_all():
        print(p)
