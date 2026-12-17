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

**For images alone**, register `Memory(recognizers={"caption": model.caption})` and use `want=("caption",)` on an image. This leaves grouping to the local rules. With `Memory(model=model)` an image supplied as bytes requests a caption by default. An explicit request such as `want=("visual", "caption")` also measures pixels. Existing captions take precedence. A URI never becomes a network request. A generated caption can be wrong. Use `m.content(ref)` to inspect the original.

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

A supplied transcript or a complete list of timed turns avoids ASR. Model-assisted grouping reads the resulting evidence. A video can use supplied captions, [frame measurements](media.md) or individual stills supplied as separate timed images. The bundled adapter processes one image per call. It does not infer identity, prosody or the meaning of an entire video.

## Two fields, no generated journal

A language model sees the current segment and numbered excerpts of eligible earlier segments. It returns a **proposal**.

```json
{"previous": 2, "state": "changed"}
```

- `previous` is a one-based position in this request. Zero means no proposal. The model never receives database keys and cannot choose another user's evidence.
- `state` is `ongoing` or `changed`. A custom adapter can also report `uncertain`. The latter keeps the last supported episode current. A change in a conversation can happen within one episode. The default two-hour separation still controls when a later text starts a new episode. Structured measurements have their own exact comparison.
- The model never writes free-form recollections. The engine builds the overview from the recorded segments. The separate image and audio adapters can generate text from raw media. Keep their originals for verification.

Explicit topics, typed readings, processor citations, measurements and pending inputs bypass this text decision. For eligible segments the local linker still runs. Exact shared identifiers and titles take priority. Otherwise, a proposed merge needs a shared cue after normalization, such as a Chinese character pair or an ASCII token at least four characters long. Conflicting titles block the proposal. With no supported proposal a local match needs at least two shared cues. If a response fails schema or bounds checks, grouping falls back to the original local rules. An unexpected runtime exception rolls back the write.

Read `episode.interpretation` from `m.memories()` for the last stored decision in an episode, when available. It records the model version, state, current evidence link and a previous link only when the proposed predecessor was in the selected memory. A missing previous link can coexist with a local grouping. The SDK omits decisions on truncated histories and question or filtered views. `m.trace` continues to report processor citations. Association alone does not establish causation.

## What a model may read

Enabling `model=` opts unconfigured streams into cross-stream comparison within the current user's journal. The default window is 365 days. Explicit streams use their own `read`, `lookback`, `limit` and `guide`. A stream declared as `Stream("notes")` can compare only its own history by default. `limit=0` passes only the new segment. Each decision is separate from a processor's hint budget.

The model gets up to 16 strictly earlier ready excerpts, each at most 256 characters, and at most 1,200 characters of the current segment. For a long history, ranked matches compete with recent evidence. The selected rows are ordered by end time, newest first. Indirect processor origins and the earliest contributing event must also be within scope. The prompt includes stream names and timestamps. A model callback is trusted code. Use separate files for independently revocable scopes. Stream policies constrain model input and processor reads. They do not implement application authorization.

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
