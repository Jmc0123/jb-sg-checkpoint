# JB–SG checkpoint

How jammed is the Woodlands checkpoint now, and when is it calmer? Every 15 minutes this repo reads the
public LTA traffic cameras, scores the queue in each direction from 0 (free) to 3 (full), and publishes the
result as a small JSON file. A private iPhone widget reads that file.

```
LTA cameras (data.gov.sg) -> GitHub Actions -> GitHub Pages: live.json, history.json -> iPhone widget
```

## How it works

1. **Measure.** For each lane area drawn in `config/cameras.json`, `src/measure.py` pools the inner features of
   YOLOX-s with a few contrast numbers, and a small support-vector regressor gives a score. Counting detected
   cars alone failed at night and in rain, where cars are only glare.
2. **Remember.** Scores are kept per 30 minutes for 12 weeks. `src/backfill.py` built the first 12 weeks from
   the API's past frames. Frames are never stored, only numbers.
3. **Forecast.** The median for the same weekday and time, shifted by how far today differs from usual. That
   shift fades with time. Public holidays and announced busy periods are left out of the pattern.

## Accuracy

Levels: 0 free, 1 slow, 2 jammed, 3 full.

**Reading a photo** (48 time slots kept out of training, scored once, Woodlands):

| Direction | Exact level | More than one level off |
| --- | --- | --- |
| JB to SG | 85.1% (40 of 47) | 0 |
| SG to JB | 87.2% (41 of 47) | 0 |

The sample is small: the true figure is likely between 78% and 92%.

This test compares lane scores after both sides went through the same combining rule, so it cannot catch a
fault in that rule. One was found on 25 December 2026 by looking at a live photo: a queue on the bridge towards
JB was ignored while the approach was free. It is mended, and changed 12 of 1,936 past slots.

**Forecast**, 30 minutes to 12 hours ahead, tested on 10 to 23 December 2026 with hourly history:

| Direction | Jammed or not (level 2 and up) | Within one level | Exact level |
| --- | --- | --- | --- |
| JB to SG | 84% | 86% | 49% |
| SG to JB | 86% | 96% | 48% |

Those two weeks fall in the December school holidays and were busier than the weeks before. Always answering
"full" would have matched the exact level more often (69% and 51%), so read the forecast as "likely jammed or
not", not as an exact level.

## Limits

- The cameras show how full the road is, not how many minutes the crossing takes.
- They do not show the immigration halls, or the queue on the Johor side of the checkpoint.
- The hand labels were made by an AI assistant looking at the photos, not by LTA or by a traffic expert.
- Holidays are only flagged. The forecast for them is likely too optimistic.
- Tuas is measured in the code but not published: it scored 83% on held-out photos, under the 85% bar set
  before the test.
- GitHub may start a scheduled run late or skip it. The next run fills the gaps from the API's past frames.

## Run it

```
pip install -r requirements.txt
# put yolox_s.onnx (YOLOX release 0.1.1rc0) into models/
python src/update.py site
python -m pytest tests
```

`src/train.py` also needs scikit-learn and the labelled photos, which are not in this repo.
`tests/labels.json` holds the labels.

## Sources and licences

- Contains information from [Traffic Images](https://data.gov.sg/collections/354/view) by the Land Transport
  Authority, accessed from data.gov.sg since 24 December 2026 and made available under the terms of the
  [Open Data Licence version 1.0](https://data.gov.sg/open-data-licence). This project is not run or endorsed
  by LTA, ICA or the Singapore Government.
- [YOLOX](https://github.com/Megvii-BaseDetection/YOLOX) by Megvii, Apache License 2.0. Its weights are
  downloaded when the workflow runs, not copied here.
