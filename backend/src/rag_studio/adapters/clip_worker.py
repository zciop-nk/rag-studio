"""Isolated offline CLIP inference; invoked only with local model files."""

import importlib
import json
import sys
from pathlib import Path

from PIL import Image


def main() -> None:
    root, model_dir = map(Path, sys.argv[1:])
    request = json.loads((root / "request.json").read_text(encoding="utf-8"))
    torch = importlib.import_module("torch")
    transformers = importlib.import_module("transformers")
    model = transformers.CLIPModel.from_pretrained(model_dir, local_files_only=True, use_safetensors=True).eval()
    processor = transformers.CLIPProcessor.from_pretrained(model_dir, local_files_only=True)
    with torch.inference_mode():
        cached = request.get("image_vectors")
        if cached is not None:
            matrix = torch.tensor(cached, dtype=torch.float32)
        else:
            vectors = []
            for name in request["images"]:
                with Image.open(root / name) as image:
                    features = model.get_image_features(**processor(images=image.convert("RGB"), return_tensors="pt"))
                    vectors.append(torch.nn.functional.normalize(features, dim=-1))
            matrix = torch.cat(vectors)
        if matrix.ndim != 2 or matrix.shape[1] != model.config.projection_dim:
            raise ValueError("invalid image vector dimensions")
        text = model.get_text_features(
            **processor(text=request["questions"], padding=True, truncation=True, return_tensors="pt")
        )
        scores = torch.nn.functional.normalize(text, dim=-1) @ matrix.T
    result = {"scores": scores.tolist(), "image_vectors": matrix.tolist()}
    (root / "result.json").write_text(json.dumps(result, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    main()
