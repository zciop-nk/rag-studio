"""docs/spikes/results.json + licenses.json → docs/spikes/README.md 결과표 생성."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
D = ROOT / "docs" / "spikes"


def v(x, unit=""):
    return "—" if x is None else f"{x}{unit}"


def main() -> None:
    res = json.loads((D / "results.json").read_text(encoding="utf-8"))
    lic = json.loads((D / "licenses.json").read_text(encoding="utf-8")) if (D / "licenses.json").exists() else {}
    m = res["machine"]
    lines = [
        "# STEP 00 Windows 설치 스파이크 결과",
        "",
        f"- 측정 환경: {m['os']} · 논리 CPU {m['cpu_count']} · RAM {m['ram_gb']}GB · {m['python']}",
        "- 측정 방법: `scripts/spikes/run_spikes.py` — 후보마다 새 venv에 `uv pip install` 후 스모크 스크립트 실행.",
        "  시간은 실측(벽시계), RAM은 스모크 프로세스 트리의 최대 RSS, 크기는 venv 폴더 합계. 첫 실행이라 모델 다운로드 시간이 스모크 시간에 포함된다.",
        "- 원자료: `results.json`, `licenses.json`. 다시 측정하려면 `uv run --no-project --python 3.12 --with psutil scripts/spikes/run_spikes.py`.",
        "",
        "| 후보 | 결과 | 설치(초) | venv 크기(MB) | 스모크(초) | 최대 RAM(MB) | 확인 내용 |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, r in res["spikes"].items():
        sr = r.get("smoke_result") or {}
        detail = {k: sr[k] for k in sr if k not in ("ok", "scores", "tokens", "quantized_scores", "fp32_scores")}
        lines.append(
            f"| {name} | {r.get('status')} | {v(r.get('install_seconds'))} | {v(r.get('venv_mb'))} | "
            f"{v(r.get('smoke_seconds'))} | {v(r.get('smoke_peak_rss_mb'))} | "
            f"`{json.dumps(detail, ensure_ascii=False)[:220]}` |"
        )
    if lic:
        lines += ["", "## 라이선스 대조 (패키지 메타데이터 + LICENSE 원문 첫 줄)", "",
                  "| 패키지 | 버전 | 메타데이터 | LICENSE 첫 줄 |", "|---|---|---|---|"]
        for name, p in sorted(lic.get("packages", {}).items()):
            meta = p.get("license_expression") or p.get("license_field") or ", ".join(p.get("classifiers") or []) or "—"
            first = "; ".join(f"{k}: {t}" for k, t in list(p.get("license_files", {}).items())[:2]) or "—"
            lines.append(f"| {name} | {p.get('version')} | {meta[:60]} | {first[:110]} |")
        lines += ["", "| 모델 | 모델 카드 license | 확인 시점 revision |", "|---|---|---|"]
        for name, mi in lic.get("models", {}).items():
            lines.append(f"| {name} | {mi.get('license', mi.get('error', '—'))} | {str(mi.get('sha', '—'))[:12]} |")
    (D / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(D / "README.md")


if __name__ == "__main__":
    main()
