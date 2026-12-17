"""Optional, offline BGE scorer for Memory(similarity=...). See docs/bge.md."""

from __future__ import annotations

import hashlib
from collections import OrderedDict
from pathlib import Path
from typing import Callable, Sequence

# BAAI/bge-small-en-v1.5, revision 5c38ec7c405ec4b44b94cc5a9bb96e735b38267a.
MODEL = "828e1496d7fabb79cfa4dcd84fa38625c0d3d21da474a00f08db0f559940cf35"
TOKENIZER = "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66"


def _checked(path: Path, expected: str) -> bytes:
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"SHA-256 mismatch for {path}, expected {expected}")
    return data


def make_similarity(model_dir: str | Path) -> Callable[[str, Sequence[str]], list[float]]:
    """Build one CPU session and reuse passage vectors across calls. No downloads."""
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer

    root = Path(model_dir)
    model = root / "model.onnx"
    if not model.is_file():
        model = root / "onnx" / "model.onnx"
    tokenizer = Tokenizer.from_str(_checked(root / "tokenizer.json", TOKENIZER).decode())
    tokenizer.enable_truncation(max_length=512)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    options.inter_op_num_threads = 1
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    session = ort.InferenceSession(
        _checked(model, MODEL), sess_options=options, providers=["CPUExecutionProvider"]
    )
    cache: OrderedDict[bytes, np.ndarray] = OrderedDict()

    def embed(texts: list[str]) -> np.ndarray:
        # Batch similar lengths to bound padding and peak memory.
        ids = [item.ids for item in tokenizer.encode_batch(texts)]
        order = sorted(range(len(ids)), key=lambda i: len(ids[i]), reverse=True)
        vectors = np.empty((len(ids), 384), dtype=np.float32)
        while order:
            width = len(ids[order[0]])
            n = min(64, 2048 // width)
            group, order = order[:n], order[n:]
            tokens = np.zeros((len(group), width), dtype=np.int64)
            mask = np.zeros_like(tokens)
            for i, index in enumerate(group):
                tokens[i, : len(ids[index])] = ids[index]
                mask[i, : len(ids[index])] = 1
            inputs = {
                "input_ids": tokens,
                "attention_mask": mask,
                "token_type_ids": np.zeros_like(tokens),
            }
            (hidden,) = session.run(None, inputs)
            cls = hidden[:, 0, :]
            vectors[group] = cls / np.linalg.norm(cls, axis=1, keepdims=True)
        return vectors

    def similarity(query: str, passages: Sequence[str]) -> list[float]:
        if not passages:
            return []
        keys = [hashlib.sha256(p.encode()).digest() for p in passages]
        unique = dict(zip(keys, passages))
        found = {k: cache[k] for k in unique if k in cache}
        missing = [k for k in unique if k not in found]
        vectors = embed([query, *(unique[k] for k in missing)])
        for key, vec in zip(missing, vectors[1:]):
            found[key] = vec.copy()
        for key, vec in found.items():
            cache[key] = vec
            cache.move_to_end(key)
            if len(cache) > 4096:
                cache.popitem(last=False)
        scores = np.stack([found[k] for k in keys]) @ vectors[0]
        return scores.clip(-1, 1).tolist()

    return similarity
