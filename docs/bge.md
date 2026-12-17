# Score candidate passages with local BGE

[The optional scorer](../benchmarks/bge.py) uses an English encoder to compare a
question with the passages selected by timem. It runs on CPU. Loading and scoring
read local files only. The standard SDK has no model dependency.

## Prepare once

Run these commands from a checkout on an internet-connected machine. The example
uses Python 3.13 and the versions used for verification. Keep the model and
environment in the ignored `build/` directory.

```sh
python3.13 -m venv build/bge-env
. build/bge-env/bin/activate
python -m pip install numpy==2.5.5 onnxruntime==1.32.0 tokenizers==0.22.2
mkdir -p build/bge
base=https://huggingface.co/BAAI/bge-small-en-v1.5/resolve/5c38ec7c405ec4b44b94cc5a9bb96e735b38267a
curl -fL "$base/onnx/model.onnx" -o build/bge/model.onnx
curl -fL "$base/tokenizer.json" -o build/bge/tokenizer.json
```

For a disconnected machine, transfer the two model files and a compatible wheel
directory prepared with `python -m pip download` for the same Python and platform.
Install those wheels with `python -m pip install --no-index --find-links WHEELS`
followed by the three pinned package names above.

The [model card](https://huggingface.co/BAAI/bge-small-en-v1.5) describes the
MIT-licensed encoder. The factory verifies both SHA-256 digests before parsing the
corresponding files. It accepts `model.onnx` either directly in the model
directory or under `onnx/`.

| Pinned file | SHA-256 |
| --- | --- |
| [model.onnx](https://huggingface.co/BAAI/bge-small-en-v1.5/blob/5c38ec7c405ec4b44b94cc5a9bb96e735b38267a/onnx/model.onnx) | `828e1496d7fabb79cfa4dcd84fa38625c0d3d21da474a00f08db0f559940cf35` |
| [tokenizer.json](https://huggingface.co/BAAI/bge-small-en-v1.5/blob/5c38ec7c405ec4b44b94cc5a9bb96e735b38267a/tokenizer.json) | `d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66` |

## Verify offline and use with Memory

Run from the checkout so Python can import the example alongside the SDK.
Reuse one scorer across queries within the same trust boundary.

```sh
PYTHONPATH=src:benchmarks python - <<'PY'
from bge import make_similarity
from timem import Memory

score = make_similarity("build/bge")
question = "Where is the spare key?"
passages = ("I left the spare key in the blue envelope.", "The train leaves at noon.")
scores = score(question, passages)
assert len(scores) == 2 and scores[0] > scores[1]

with Memory(similarity=score) as memory:
    memory.add(passages[0], source="key")
    memory.add(passages[1], source="train")
    story = memory.recall(question, limit=1)
    assert [ref.source for ref in story.sources] == ["key"]
    print(story.sources)
PY
```

The callback receives the question and an ordered sequence of passages.
It returns one cosine similarity per passage, in the same order. timem
combines that signal with its local ranking. The callback only sees the
candidate text passed to it. A relevant passage outside that candidate set
cannot gain a score from the model.

## Reproduce a development run

Prepare the pinned [public datasets](public.md) before going
offline. Use one worker and compare the same mode, split and limit with and
without `--model-dir`. For a quick check add `--shard 0/5` to both LoCoMo runs.

```sh
PYTHONPATH=src python benchmarks/public.py locomo-turn build/locomo10.json --split dev --limit 10
PYTHONPATH=src python benchmarks/public.py locomo-turn build/locomo10.json --split dev --limit 10 --model-dir build/bge
PYTHONPATH=src python benchmarks/public.py lme-both build/longmemeval_s_cleaned.json --split dev --limit 10 --model-dir build/bge
```

The encoder takes the first 512 tokens of each input, including special tokens.
It reads the 384-dimensional CLS vector, normalizes to unit length, and uses the
same encoding for queries and documents without a prompt. Text beyond the cutoff
cannot influence the vector. A long session can therefore score differently
from its individual turns. The benchmark measures source retrieval. The encoder
does not generate an answer.

The scorer keeps up to 4,096 passage vectors in RAM, keyed by a digest of the
exact text. It writes no vectors to disk. Vectors can still contain sensitive
information. Dispose of the scorer when its data must leave memory. Deleting
a source in timem does not evict a vector from this separate cache.
