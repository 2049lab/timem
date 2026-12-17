# Can a description retrieve the original photo?

The [visual runner](../benchmarks/visual.py) indexes 48 real photos from
[COCO 2017 validation](https://cocodataset.org/#download). For each photo, four
different human captions serve as held-out queries against the same 48
candidates. A hit requires the original photo's exact source reference.

## Results

| Text available at write time | Captions | Mean words | R@1 | R@5 |
| --- | ---: | ---: | ---: | ---: |
| Pixel measurements only | 0 | — | 0/192 (0%) | 0/192 (0%) |
| One separate human caption | 48 | 10.0 | 98/192 (51.04%) | 115/192 (59.90%) |
| Qwen3-VL-2B-Instruct, 4-bit MLX | 48 | 27.8 | 133/192 (69.27%) | 156/192 (81.25%) |

The local image processor measures properties such as dimensions and brightness.
It has no names for the objects or actions in a photo.
At each budget the retriever returned no sources for 192 queries without
captions, 57 with a human caption and 15 with a generated caption.
Generated descriptions were longer on average than the single human reference,
giving text retrieval more words to match. Length uses whitespace splitting.
The human arm is a point of comparison, with no guarantee of an upper bound.

This is a small project-defined retrieval task on public data. The four queries
for each photo share the same target. Training exposure to COCO is unknown.
These numbers cannot establish caption accuracy or generalization to private
photos. [Cross-day grouping](revisit.md) tests a different use of the same sample.

## How inputs stay separate

1. Sort all 5,000 validation filenames by their SHA-256 digest and take the first
   48, without reading caption content. Sort each photo's five annotations by
   numeric ID, trim surrounding whitespace and reserve the first for the human
   arm. The runner rejects case-insensitive overlap with any query.
2. Start a fresh in-memory database per arm. Write each JPEG into the image
   stream with an ordinal source ID and a synthetic timestamp one day apart.
   Only the human arm gets its reserved caption. The vision arm uses
   `Memory(recognizers={"caption": model.caption})` and `want=("caption",)`.
   Its [fixed prompt](../src/timem/inference.py) asks for visible evidence.
   Only image pixels and that prompt reach the model. The SDK fits each image into
   768 × 768 pixels and uses temperature 0 with a 128-token generation limit.
3. Query after all writes. The same local text retriever handles every arm,
   with no model-based grouping or answer grading. Request
   `m.recall(question, limit=k).sources` separately for each budget because a
   story displays evidence chronologically. Empty results count as misses.

## Reproduce

Run from a checkout. The first command sequence fetches the validation
caption member of the official archive via HTTP range and the 48 JPEGs.
It runs both controls. Omit `--download` for subsequent offline runs.

```sh
python3.13 -m venv build/visual-env
build/visual-env/bin/python -m pip install pillow==13.0.0
PYTHONPATH=src build/visual-env/bin/python benchmarks/visual.py build/v060/visual --download
```

For the model arm, we used Python 3.13.13 on Apple silicon and pinned the
[MLX model](https://huggingface.co/mlx-community/Qwen3-VL-2B-Instruct-4bit)
to the following revision. The SDK computed model version
`mlx/b70456765554ae4f5fbe77aa9ce4caaccc66ee0d498f844bc915ecd19e923a3b`.
Model output can vary across hardware and versions.

```sh
build/visual-env/bin/python -m pip install mlx==0.32.5 mlx-vlm==0.8.5 transformers==5.27.1 huggingface-hub==2.8.0 numpy==2.5.5
build/visual-env/bin/hf download mlx-community/Qwen3-VL-2B-Instruct-4bit \
  --revision 9c4f5209e57b31f4b9dfba735de3fb983739c9cc \
  --local-dir build/v060/Qwen3-VL-2B-Instruct-4bit
PYTHONPATH=src HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  build/visual-env/bin/python benchmarks/visual.py build/v060/visual \
  --mlx build/v060/Qwen3-VL-2B-Instruct-4bit
```

The runner verifies SHA-256 of `captions_val2017.json` and the concatenated
binary SHA-256 digests of all 48 JPEGs in sample order. It prints aggregate JSON.
See [COCO Captions](https://arxiv.org/abs/1504.00325) and
[COCO terms](https://cocodataset.org/#termsofuse) for the original data.
No images, captions or weights ship with this repository.
