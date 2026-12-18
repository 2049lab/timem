# What survives 2,400 hourly reports?

A greenhouse vent stays open for weeks, needs three repairs and eventually closes
for winter. Two unconfirmed fault reports arrive last. Can a short overview show
when the vent changed state and still lead back to the repair records?

Run the [synthetic replay](../benchmarks/retention.py) from the repository root.
It needs Python 3.9+ and no model, data download or third-party package.

```sh
PYTHONPATH=src python benchmarks/retention.py
```

To compare the same script against [the earlier SDK](https://github.com/2049lab/timem/commit/f72fbac)
in a checkout with that commit, extract its source into a fresh directory.

```sh
mkdir -p build/retention-old
git archive f72fbac src | tar -x -C build/retention-old
PYTHONPATH=build/retention-old/src python benchmarks/retention.py
```

## Results

| Check | f72fbac | Adaptive highlights |
| --- | ---: | ---: |
| Overview characters before / after corrections | 62 / 62 | 1,909 / 1,911 |
| Distinct target states quoted | 1/4 | 4/4 |
| Verified highlight links | API unavailable | 33/33 |
| Selected times with exact links | API unavailable | 5/5 |
| Current episode ends at last confirmed reading | Yes | Yes |
| Repairs absent from both overview and 1,000-source page | 3/3 | 1/3 |
| Repairs recovered with two segments and 160 characters per query | 3/3 | 3/3 |

Except for character counts, the two snapshots gave identical totals. The new
overview uses more space to show the history. Both versions retrieved all three
repair details. Two repairs now appear directly in the overview. The third
requires a targeted read. The number of links depends on the sequence of
observations and changes. The journal retains all the underlying evidence.

## What counts

- One hundred days produce 2,400 hourly reports. Every sixteenth report includes
  another greenhouse's reading first. These 150 extra readings test whether a
  link identifies the right part of a source. Seventeen target readings are
  tentative. Typed observations provide subject and measurement name. There
  are no topic labels.
- After ingestion, two edits correct the original state and the material used
  in the hinge repair. Both reads run after the edits, with `as_of` set first
  before the corrections and then after them.
- The five target times are the opening, last confirmed change, last confirmation
  and last two reports. The change and the confirmation share the same value,
  giving four distinct states. A highlight must resolve in the story, match the
  expected version, locator, time and source payload, appear as a dated quote
  and pass `trace` at the same cutoff.
- Three questions ask about repairs at hours 300, 600 and 900. A hit requires
  both the correct detail in `recall(..., limit=2, budget=160).overview` and the
  same detail in a segment from the expected source revision. The hinge answer
  changes from brass to ceramic. These probes share words with the reports and
  test exact evidence recovery in one fictional history.
