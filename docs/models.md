# Let a model help with writes

A model can describe pixels, transcribe a clip or help decide which earlier experience a new observation continues. You can enable each separately. The base install uses local rules. No account or network service is required.

## Try it locally

On Apple silicon we tested Python 3.13 and MLX-VLM 0.8.5. Choose a trusted local vision-language model. The following example uses [Qwen3-VL-4B-Instruct](https://huggingface.co/mlx-community/Qwen3-VL-4B-Instruct-4bit). The download is separate from the SDK.

```sh
python -m pip install 'timem-core[mlx]' 'mlx-vlm==0.8.5'
hf download mlx-community/Qwen3-VL-4B-Instruct-4bit \
    --revision 2fd8dacbdb8f1e54b8c005f081ec5bf79c56376b \
    --local-dir build/v060/Qwen3-VL-4B-Instruct-4bit
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
python examples/model.py --mlx build/v060/Qwen3-VL-4B-Instruct-4bit
```

Run the last command from a checkout. The [example](../examples/model.py) creates a blue circle, supplies only its pixels and adds an account two days later. It prints the actual reading and checks that editing the account preserves the earlier view. The same script runs without arguments to show the default measurements.

```python
from timem import Memory, Model

def remember(folder, pixels):
    model = Model.mlx(folder)
    with Memory(model=model) as m:
        photo = m.add(stream="image", content=pixels, at="2025-04-01T12:00:00Z")
        m.add("The blue circle on white became the book cover.", at="2025-04-03T10:00:00Z")
        for story in m.memories():
            print(story.overview)
            for episode in story.episodes:
                print(episode.phase, episode.interpretation)
        return m.get(photo).data, m.content(photo)
```

**For images alone**, register `Memory(recognizers={"caption": model.caption})` and use `want=("caption",)` on an image. This leaves grouping to the local rules. With `Memory(model=model)`, image bytes without a text description request a caption by default. An explicit request such as `want=("visual", "caption")` also measures pixels. Existing captions take precedence. A URI never becomes a network request. A generated caption can be wrong. Use `m.content(ref)` to inspect the original.

**For audio**, install `timem-core[speech]`. The [speech guide](speech.md) shows how to prepare local Whisper weights. Combine both kinds of input in one journal when authorized.

```python
from datetime import timedelta
from timem import Memory, Model, Recognizer, Stream

def open_journal(path, vision_dir, speech_dir):
    sight = Model.mlx(vision_dir)
    speech = Recognizer.whisper(speech_dir)
    return Memory(path, model=sight, recognizers={"transcript": speech}, streams=[
        Stream("camera", "image", read=("recorder",), lookback=timedelta(days=7)),
        Stream("recorder", "audio", want=("transcript",), read=("camera",),
               lookback=timedelta(days=7), limit=6),
    ])
```

A supplied transcript or a complete list of ready text turns can satisfy a transcript request without ASR. Model-assisted grouping reads the resulting evidence. A video can use supplied captions, [frame measurements](media.md) or individual stills supplied as separate timed images. The bundled adapter processes one image per call. It does not infer identity, prosody or the meaning of an entire video.

## How TiMem checks a proposed match

Suppose entry 1 says “Unpack a telescope” and the new note says “Aim the instrument at Jupiter”. An adapter can connect them even though the descriptions share no significant words.

```json
{"previous": 1, "state": "same", "quotes": ["telescope", "instrument"]}
```

`previous` selects an entry by its one-based position in this prompt. Return `{"previous": 0, "state": "ongoing"}` for no match. The model sees excerpts and cannot supply a database key.

For a match, quote the selected earlier excerpt first and the new excerpt second. Each quote must match the excerpt exactly, including case and spaces. Its trimmed length must be 2–180 characters. TiMem checks the displayed excerpts, including on cache hits. A quote from another entry or from beyond the visible text invalidates the entire reply. Local rules then handle grouping, as they do for invalid JSON, unknown fields or an out-of-range index. A callback exception rolls back the write.

Two valid quotes show that the words occurred. They cannot prove that the experiences belong together. Conflicting recognized titles such as `《Dawn》` and `《Dusk》` or distinct codes such as `X17` and `Y19` block a proposed match. An exact local title or code match takes priority. Older adapters can omit `quotes`, in which case a proposed connection needs a shared text cue beyond the speaker or addressee.

| Proposed `state` | Effect |
| --- | --- |
| `same` | An accepted match can keep one occurrence together across a gap longer than two hours. |
| `continued` | Connect a later observation to the memory. The usual time window determines the episode boundary. |
| `changed` | Signal a milestone. A change within a short conversation can remain in that episode. |
| `uncertain` | Keep the report tentative and preserve the last supported episode as current. |
| `ongoing` | Apply the ordinary grouping rules. |

A model state and an episode phase answer different questions. For example, an episode can still have phase `started` after a `changed` report. Without an accepted predecessor, `same` and `continued` revert to `ongoing`. See [how episodes evolve](architecture.md).

The text decision skips segments with explicit topics, structured readings, processor citations, whole-source measurements, and pending or uncertain status. On an untruncated history from `m.memories()`, inspect `episode.interpretation` for the last available decision in an episode. It includes the model version, state, evidence link and an optional previous link. A local association can exist without a previous link. Use `m.trace` for processor citations. The model's quotes never become new journal entries.

## What a model may read

Enabling `model=` opts unconfigured streams into cross-stream comparison within the current user's journal. The default window is 365 days. Explicit streams use their own `read`, `lookback`, `limit` and `guide`. A stream declared as `Stream("notes")` can compare only its own history by default. `limit=0` passes only the new segment. Each decision is separate from a processor's hint budget.

The model gets up to 16 strictly earlier ready excerpts, each at most 256 characters, and at most 1,200 characters of the current segment. For long histories, recent evidence and ranked matches compete for those slots. A stream with access to all streams can also revisit eligible highlights from the strongest match. Earlier sources must end before the current source starts, even when a [timed turn](sequences.md) occupies only part of a recording. Entries are ordered by source end time, newest first. Indirect processor origins and the earliest contributing event must also be within scope. The prompt includes stream names and timestamps. A model callback is trusted code. Use separate files for independently revocable scopes. Stream policies constrain model input and processor reads. They do not implement application authorization.

Calls run synchronously inside SQLite writes. The SDK caches a decision per user, model version and exact prompt. A correction can change later prompts and incur additional calls. A retry with identical inputs reuses its result. Historical reads never run the supplied generation callback. A past snapshot that needs reconstruction can reuse exact cached decisions with the matching model configured. If there is no matching cached decision, it uses local rules. Backdating observation time or changing policy can therefore change the reconstruction. Tombstones retain earlier revisions, model outputs and bytes.

## Bring another model

Any synchronous backend can implement the same two-argument interface. It receives text and optional image bytes. Return the completion as a string. With a text-only backend, return an empty string for unsupported images so they stay pending. Keep the version tied to weights, decoding and configuration. The adapter below expects a caller-supplied local text function.

```python
from timem import Memory, Model

def open_text_journal(complete):
    def generate(prompt, image):
        if image is not None:
            return ""
        return complete(prompt)
    return Memory(model=Model("local-text-v1", generate))
```

Only use a remote service with explicit permission to send the selected excerpts and images. Local MLX initialization hashes the model files unless you supply `version=`. Change that version when changing model behavior. You can open a model-written journal without loading weights for ordinary reads with the original stream policy. Writes require the matching configuration. See [upgrades](releasing.md) for rebuilding with a new model.

[Measured results](model-evaluation.md) · [Architecture](architecture.md) · [Processor examples](processors.md)
