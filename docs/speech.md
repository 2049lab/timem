# Can a short quote find the original recording?

The [speech runner](../benchmarks/speech.py) writes the same 73 audio clips
to two fresh databases. Only one has a local speech recognizer. Given a few
words from the reference text, can `Memory.search` retrieve the right clip?

| Input | Transcripts | Word error rate | Source R@1 | Source R@5 |
| --- | ---: | ---: | ---: | ---: |
| Audio alone | 0/73 | 100% | 0/73 | 0/73 |
| Audio + Whisper tiny | 73/73 | 11.30% | 65/73 (89.04%) | 68/73 (93.15%) |

Both runs recovered **73/73 original recordings** byte for byte through
`Memory.memories()`, `story.sources` and `Memory.content(ref)`. Without a
recognizer, each transcript stays pending. Scoring those empty hypotheses
counts all 1,150 reference words as deletions. With ASR, 130 word edits
remained and five quotes missed the source even in the first five results.

Whisper produced 101 timed segments across 73 clips. Eighteen clips had
more than one segment. In a separate control on the same checkout, indexing
the same transcripts as whole clips also yielded 65/73 hits at rank one and
68/73 in the top five. The earlier 0.6.0 run reported 66/73 at rank one.
The control found no aggregate loss from segmentation on this checkout.
To repeat the control, replace
`asr` with `Recognizer(asr.version, asr.run)` when registering the recognizer
in the runner's `compare` function.

We used the entire [clean validation fixture](https://huggingface.co/datasets/hf-internal-testing/librispeech_asr_dummy/tree/5be91486e11a2d616f4ec5db8d3fd248585ac07a)
from [LibriSpeech](https://www.openslr.org/12/) (CC BY 4.0). It contains
481 seconds of English audiobook speech, one reader and three chapters.
The scope is quote lookup on that fixture. It gives no estimate for the full
LibriSpeech test set, meetings, spontaneous speech or paraphrased questions.
We cannot exclude overlap with the model's training data.

## Use local ASR in an application

For timed segments, install the checkout with `python -m pip install '.[speech]'`.
Version 0.6.0 on PyPI supports full transcripts. Prepare a local
faster-whisper directory, such as the one below. The SDK requires
the weights, configuration and tokenizer on disk. It never downloads a model.

```python
from timem import Memory, Recognizer, Stream

def index_recordings(database, model_dir, recordings):
    speech = Recognizer.whisper(model_dir, language="en")
    audio = Stream("audio", "audio", want=("transcript",))
    with Memory(database, streams=[audio], recognizers={"transcript": speech}) as m:
        for source, start, end, raw_bytes in recordings:
            m.add(stream="audio", source=source, at=start, end=end, content=raw_bytes)
        return m.memories()
```

Registering Whisper as `transcript` stores the full string in
`m.get(ref).data["transcript"]`. A summary that depends on `transcript`
receives that string. The same decode supplies `data["chunks"]` when
Whisper returns usable times. Each timed entry has `text` and two offsets
in seconds relative to the recording, `start` and `end`. Words without a valid span
keep their text. Supplying a transcript or complete chunks, subtitles or
segments skips ASR. Empty recognition leaves a pending result.

Give the recording a start and end time to search within it. A search
hit's `interval` gives its absolute span, while `at` and `end` still refer
to the whole recording. With no duration or an out-of-bounds span, the
locator keeps the relative times and `interval` falls back to the recording.
For example, the fifth fixture clip lasts 29.4 seconds. In a separate
check with that duration supplied, searching from 9 to 9.1 seconds
returned just the second of six segments, `$.chunks[1] @ 6.72s–11.68s`.
These times are model estimates. The fixture has no word-level time labels.

Omit `language` to let a multilingual model detect it per recording.
Instantiate the recognizer once and reuse it across writes. The default
cache version hashes the model files, engine version and decoder settings.
Passing `version="my-local-model-1"` skips hashing and makes the caller
responsible for changing the version when any of those inputs change.
To refresh an existing clip with a different recognizer, call
`m.update(ref, want=("transcript",))`.

## Where the reference words enter

1. Read only the `audio.bytes` column. Each stream uses
   `Stream("audio", "audio", want=("transcript",))`. Both stores receive
   the original bytes and the row number as source. Synthetic timestamps
   are one minute apart. No duration, path, title, speaker, topic or subtitle
   enters a write. The benchmark scores source lookup. It does not measure
   timestamp accuracy.
2. One store registers `Recognizer.whisper(path, language="en")` for `transcript`.
   The [local model](https://huggingface.co/Systran/faster-whisper-tiny/tree/d90ca5fe260221311c53c58e660288d3deb8d356)
   decodes each clip independently in English on four CPU threads with int8,
   beam size 5, temperature 0, no voice activity filter and no prompt.
   The recognizer sees only the clip's bytes.
3. After both stores pass the evidence check, read the reference `text`
   column. Apply Unicode NFKC and case folding to both texts, map curly
   apostrophes to ASCII and split into English letters and digits, keeping
   internal apostrophes. Numbers and abbreviations stay as written.
   Sum word-level Levenshtein distances over clips and divide by the total
   reference word count. This is the runner's own normalization.
4. Take three consecutive words centered in each normalized reference,
   choosing the left window on ties. Use the entire reference when shorter.
   Keep every query, including common words. Call `memory.search(query, limit=5)`
   without filters or a reranker. Count a hit only when the exact source
   revision appears within the first one or five segments. Multiple segments
   from one clip can occupy multiple slots. A matching quote in another
   recording earns no credit.

## Reproduce locally

From a checkout, use Python 3.13. The commands below install the optional
dependencies and download public files. The runner checks the SHA-256 of
all five files before use and needs no network access or API key. We ran
on macOS arm64 with Python 3.13.13 and the versions pinned below.
Other CPU kernels can change the decoded words.

```sh
set -e
d=build/v060/speech
mkdir -p "$d/tiny"
python3.13 -m venv "$d/venv"
"$d/venv/bin/python" -m pip install --only-binary=:all: \
  faster-whisper==1.2.1 ctranslate2==4.9.3 av==15.1.0 \
  numpy==2.5.5 tokenizers==0.23.3 pyarrow==26.0.1

hub=https://huggingface.co
data=5be91486e11a2d616f4ec5db8d3fd248585ac07a
model=d90ca5fe260221311c53c58e660288d3deb8d356
curl -fL "$hub/datasets/hf-internal-testing/librispeech_asr_dummy/resolve/$data/clean/validation-00000-of-00001.parquet" -o "$d/validation.parquet"
for file in config.json model.bin tokenizer.json vocabulary.txt; do
  curl -fL "$hub/Systran/faster-whisper-tiny/resolve/$model/$file" -o "$d/tiny/$file"
done

HF_HUB_OFFLINE=1 PYTHONPATH=src "$d/venv/bin/python" benchmarks/speech.py \
  "$d/validation.parquet" --model-dir "$d/tiny"
```

For a smaller example of registering a recognizer and reusing existing
transcripts, see the [media guide](media.md).
