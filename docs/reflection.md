# Evidence for a changing plan

A person hopes to publish a family bird guide. In autumn they switch to recording calls because the birds are hard to photograph. The first record provides a goal. The later decision makes a new interpretation possible. The two records can be reviewed together even if neither month has enough evidence for a story on its own.

`timem.reflection.replay` reads ordered batches of passages for one person. A text model proposes what mattered during each period, then compares it with earlier statements. A separate call to the same model gets the draft and just its cited passages. It can narrow the account or discard it. A claim remains a hypothesis after both calls. Only the person knows whether the account fits.

## Inputs

Use the current, authorized versions of the originals. Keep source IDs stable and group by occurrence time using the source's calendar. The host controls the sampling budget and access policy. A simple input looks like this.

```python
from timem.reflection import OWNER, replay

june = [dict(id="p1", source="journal-1", utterance="turn-1", at=1748865600,
             day="2025-06-02", kind=OWNER, quote="我想给家人做一本候鸟图鉴。")]
october = [dict(id="p2", source="journal-2", utterance="turn-2", at=1759492800,
                day="2025-10-03", kind=OWNER, quote="因为鸟很难拍清，候鸟图鉴先改为录鸟鸣。")]

def update(model, previous_cache, still_authorized):
    return replay([june, october], model, previous_cache, limit=1, current=still_authorized)
```

- Use `OWNER` for verified owner turns and `CONTEXT` for material with uncertain authorship. Share an utterance ID across excerpts of one statement. The fallback identity uses the source and instant. Supply `day` for the original local calendar date. If omitted, the host time zone applies.
- A generator has a stable string `version` and `generate(prompt, None) -> str`. The prompts and reader output use Chinese. Select an authorized provider explicitly. The module contains no network client or default model. The provider receives selected passage text and dates. Keep its logs private.
- The callback checks the current input generation before each request. The host must check it again before publishing or displaying results. Discard results on a race. When inference fails, retry from the last successful checkpoint.

## Interpretation and reuse

The three return values are dated cards, the replacement cache and the number of periods resolved. A resolved period may have no claims. A positive limit budgets newly processed periods. Zero reconstructs only verified cache hits. Keep one cache per person and authority boundary. Replace the old cache atomically, including when the new result is empty. The cache contains private derived text.

The reader selects up to 14 owner passages and three contextual passages in a period. For small comparisons it reads up to five earlier statements and seven current passages. As the history grows it indexes words and short phrases from earlier owner statements. It selects at most two disjoint pairs per period for separate model calls. Shared vocabulary only proposes a comparison. The model may decline it. Earlier intentions can be revisited even when a prior model call produced no story. New comparisons receive source text, never previously generated reasons. A single period without owner evidence creates no claim.

Each item carries `title`, `what`, `why`, `change`, `uncertainty` and original `events`. A claim requires at least two different numbered passages. An attributed reason requires independent owner statements. A comparison requires owner statements on both sides. The verifier can only cite a subset of that candidate's references. The host binds the numbers back to the originals. Treat generated strings as untrusted plain text.

`start` and `end` bracket the cited events. `basisStart` and `basisEnd` cover the whole model input. Check the latter against a time filter before showing a card. Replaying earlier dates against current permissions reconstructs a view of visible evidence. It cannot recover an original that has since been withdrawn.

The cache key includes the reader revision, model version, comparison boundary and exact ordered model inputs. Bump the reader revision when changing prompts or interpretation rules. An edited period can change subsequent comparisons. Unchanged independent readings remain reusable. The model can still miss a connection, conflate two projects, or assign a plausible but unwarranted purpose. The [deterministic reader](directions.md) provides a separate path to explicit statements. Neither reader changes a saved goal.
