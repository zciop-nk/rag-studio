# Experimental visual retrieval

Local CLIP text-to-image similarity, independent of the text pipeline. Explicit snapshot and local consent are required. Up to 20 image/PDF pages; original SHA-256 verified. No model download at runtime. Scores are cosine similarities, not answer confidence. PDF pages are rasterized, not decomposed into embedded figures. Embeddings are recomputed per request. No cross-modal fusion or Korean accuracy claim.

Setup a separate Python environment with transformers==4.49.0, torch, Pillow and download a trusted CLIP safetensors checkpoint into a local directory in advance. Set RS_CLIP_PYTHON and RS_CLIP_MODEL_DIR. Install pypdfium2 in the Studio environment for PDF search. Model weights hash is returned. Do not promote to default before real retrieval evaluation.
