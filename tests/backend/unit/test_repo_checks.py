"""토큰 lint·비밀 검사 스크립트가 위반을 실제로 잡는지(= CI가 실패하는지) 확인한다."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[3]


def load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


lint_tokens = load("lint_tokens")
check_secrets = load("check_secrets")


def write(p: Path, text: str) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


# ---------------------------------------------------------------- 토큰 lint


def test_token_lint_passes_on_real_frontend():
    assert lint_tokens.lint([ROOT / "frontend" / "src"]) == []


def test_token_lint_flags_css_violations(tmp_path: Path):
    f = write(
        tmp_path / "bad.css",
        ".a { color: #ff0000; font-size: 13px; padding: 8px 4px; background: rgb(0,0,0); line-height: 1.5; }\n"
        ".b { margin: 0; gap: var(--space-2); border: 1px solid var(--color-line); }\n",
    )
    errs = lint_tokens.lint([f])
    joined = "\n".join(errs)
    assert "color" in joined and "font-size" in joined and "padding" in joined and "background" in joined
    assert "line-height" in joined
    assert not any(":2:" in e for e in errs)  # 0·var()·1px 테두리는 허용
    assert lint_tokens.main([str(f)]) == 1


def test_token_lint_flags_inline_styles(tmp_path: Path):
    f = write(
        tmp_path / "Bad.tsx",
        "export const X = () => <div style={{ fontSize: 13, color: '#333', padding: '8px' }} />;\n",
    )
    errs = lint_tokens.lint([f])
    assert len(errs) == 3


def test_token_lint_allows_token_vars(tmp_path: Path):
    f = write(
        tmp_path / "Ok.tsx", "export const X = () => <div style={{ fontSize: 'var(--fs-body)', margin: 0 }} />;\n"
    )
    assert lint_tokens.lint([f]) == []


def test_token_lint_ignores_non_style_options(tmp_path: Path):
    # 라이브러리 옵션 객체의 padding(비율)은 CSS가 아니므로 잡지 않는다
    f = write(
        tmp_path / "Flow.tsx", "export const X = () => <Flow fitViewOptions={{ padding: 0.1, minZoom: 0.5 }} />;\n"
    )
    assert lint_tokens.lint([f]) == []
    g = write(tmp_path / "Multi.tsx", "export const Y = () => <div\n  style={{\n    fontSize: 13,\n  }}\n/>;\n")
    assert len(lint_tokens.lint([g])) == 1  # 여러 줄 style 객체도 검사


def test_tokens_file_itself_is_skipped(tmp_path: Path):
    f = write(tmp_path / "tokens.css", ":root { --color-bg: #F5F6F7; --fs-body: 13px; }\n")
    assert lint_tokens.lint([tmp_path]) == []
    assert f.exists()


# ---------------------------------------------------------------- 비밀 검사


def test_secret_scan_detects_keys(tmp_path: Path):
    fake = "sk-" + "a" * 30
    db_url = "postgresql://user:" + "hunter22@host/db"  # 비밀 검사가 이 파일 자체를 잡지 않도록 나눠 쓴다
    f = write(tmp_path / "config.py", f'KEY = "{fake}"\nURL = "{db_url}"\n')
    errs = check_secrets.scan([str(f)])
    assert any("OpenAI" in e for e in errs) and any("DB URL" in e for e in errs)


def test_secret_scan_forbidden_files(tmp_path: Path):
    for name in (".env", "data/app.db", "models/e5/model.onnx"):
        write(tmp_path / name, "x")
    errs = check_secrets.scan([str(tmp_path / n) for n in (".env", "data/app.db", "models/e5/model.onnx")])
    assert len(errs) == 3
    assert check_secrets.scan([str(write(tmp_path / ".env.example", "OPENAI_API_KEY=\n"))]) == []


def test_secret_scan_allow_marker_and_clean_repo(tmp_path: Path):
    fake = "ghp_" + "b" * 36
    f = write(tmp_path / "t.py", f'TOKEN = "{fake}"  # check-secrets: allow\n')
    assert check_secrets.scan([str(f)]) == []
    assert check_secrets.scan(check_secrets.tracked_files()) == []
