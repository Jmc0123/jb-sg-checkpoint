# JB–SG checkpoint

How jammed is the Woodlands checkpoint now, and when is it calmer? An iPhone widget that tells you before you
leave home, from the public LTA traffic cameras.

![The widget in three sizes](docs/widget.png)

*Drawn from the widget's code with the live data and LTA photo of 26 December 2026, 3:46 am. On an iPhone the
fonts look slightly different.*

- **Now:** free, slow, jammed or very jammed, in both directions.
- **Next 12 hours:** one bar for each half hour.
- **Usual week:** which hours are calm on which day.
- **Latest camera photo**, straight from the official feed.

[Install it](#install-it-on-your-iphone) · [Read it](#read-the-widget) · [How it works](#how-it-works) ·
[Accuracy](#accuracy) · [Limits](#limits)

## Install it on your iPhone

You need:

- an iPhone with iOS 26.4 or later (the extra large size needs iOS 27)
- the newest [Claude app](https://claude.com/download), with a plan that has widgets. In December 2026 that is
  Pro, Max or Ultra, in beta. Making the widget counts toward your plan's usage.

Claude widgets cannot be shared by link yet, so your own Claude makes your copy from the code in this repo. You
do not need a server, an API key or a fork.

**1. Make your copy.** Open a new chat in the Claude app and send this:

```text
Make me an iPhone Home Screen widget from these two files.
Use them as they are, and do not redesign it.
https://raw.githubusercontent.com/Jmc0123/jb-sg-checkpoint/main/widget/widget.js
https://raw.githubusercontent.com/Jmc0123/jb-sg-checkpoint/main/widget/widget.json
```

The widget is in Chinese. For English, add: `Translate the words on it into English.`

If Claude cannot open the links, download [widget.js](widget/widget.js) and [widget.json](widget/widget.json)
and attach them to the chat.

**2. Allow its data.** Open the widget from the chat. If it asks, tap **Review** or **Allow**. It reads three sites:

| Site | What for |
| --- | --- |
| `jmc0123.github.io` | the levels and the forecast from this repo |
| `api.data.gov.sg` | the list of the latest camera photos |
| `images.data.gov.sg` | the photos |

**3. Put it on your Home Screen.**

1. Touch and hold the Home Screen, then tap **Edit** and **Add Widget**.
2. Choose **Claude**, swipe to **Widgets**, pick a size and tap **Add Widget**.
3. Tap **Choose**, then pick your checkpoint widget.

| Size | Shows |
| --- | --- |
| Small | the level now and when it changes |
| Medium | adds the other direction and the next 12 hours |
| Large | adds the camera photo |
| Extra large | adds the usual week |

**If something is off**

- *No "Widgets" under Claude:* update iOS and the Claude app, and check that your plan has widgets.
- *It says 按平时估计 (usual pattern only):* it has no fresh data. Tap refresh, and check the access in step 2.
- *The numbers are a little old:* iOS decides when a widget reloads, about every 15 to 60 minutes. Tap refresh.

More help: [Claude's guide to widgets](https://support.claude.com/en/articles/18999074-make-your-own-home-screen-widgets-with-claude-for-ios).

## Read the widget

![Each part of the widget explained](docs/guide.png)

Times are Singapore time. In a holiday period, do not rely on its promise of a calmer hour: see
[Accuracy](#accuracy).

## How it works

Every 15 minutes or so, GitHub Actions scores the queue in each direction from 0 (free) to 3 (very jammed) and
publishes the result as a small JSON file.

```
LTA cameras (data.gov.sg) -> GitHub Actions -> GitHub Pages: live.json, history.json -> iPhone widget
```

1. **Measure.** For each lane area drawn in `config/cameras.json`, `src/measure.py` pools the inner features of
   YOLOX-s with a few contrast numbers, and a small support-vector regressor gives a score. Counting detected
   cars alone failed at night and in rain, where cars are only glare.
2. **Remember.** Scores are kept per 30 minutes for 12 weeks. `src/backfill.py` built the first 12 weeks from
   the API's past frames. Frames are never stored, only numbers.
3. **Forecast.** The median for the same weekday and time, shifted by how far today differs from usual. That
   shift fades with time. Public holidays and announced busy periods are left out of the pattern.

## Accuracy

Levels: 0 free, 1 slow, 2 jammed, 3 very jammed.

**Reading a photo** (48 time slots kept out of training, scored once, Woodlands):

| Direction | Exact level | More than one level off |
| --- | --- | --- |
| JB to SG | 85.1% (40 of 47) | 0 |
| SG to JB | 87.2% (41 of 47) | 0 |

The sample is small: the true figure is likely between 78% and 92%.

This test compares lane scores after both sides went through the same combining rule, so it cannot catch a
fault in that rule. One was found on 25 December 2026 by looking at a live photo: a queue on the bridge towards
JB was ignored while the approach was free. It is mended, and changed 12 of 1,936 past slots.

**Forecast**, 30 minutes to 12 hours ahead. "Jammed" is level 2 and up:

| Fortnight | Direction | Jammed or not, right | Always saying "jammed" | When it said "not jammed", it was right |
| --- | --- | --- | --- | --- |
| 13 to 26 Nov 2026, ordinary | JB to SG | 84% | 55% | 91% |
| 13 to 26 Nov 2026, ordinary | SG to JB | 90% | 69% | 83% |
| 11 to 24 Dec 2026, school holidays | JB to SG | 87% | 82% | 59% |
| 11 to 24 Dec 2026, school holidays | SG to JB | 86% | 90% | 41% |

In ordinary weeks the forecast is useful. In the school holidays its promise of a calmer hour is close to a coin
toss, and towards JB it does worse than always saying "jammed". The exact level is right 50% to 68% of the time.
The one tuned number (how fast today's shift fades) was chosen on weeks that include the November fortnight.

## Limits

- The cameras show how full the road is, not how many minutes the crossing takes.
- They do not show the immigration halls, or the queue on the Johor side of the checkpoint.
- The hand labels were made by an AI assistant looking at the photos, not by LTA or by a traffic expert.
- This is a personal project. It can stop or be wrong at any time.
- Holidays are only flagged. The forecast for them is likely too optimistic.
- Tuas is measured in the code but not published: it scored 83% on held-out photos, under the 85% bar set
  before the test.
- GitHub's scheduler often starts late or not at all, so each run starts the next one after a pause of about
  13 minutes. The schedule is a backup. A run fills any gap from the API's past frames.

## Run the code

```
pip install -r requirements.txt
# put yolox_s.onnx (YOLOX release 0.1.1rc0) into models/
python src/update.py site
python -m pytest tests
```

`src/train.py` also needs scikit-learn and the labelled photos, which are not in this repo.
`tests/labels.json` holds the labels.

## Sources and licences

- The code in this repo is under the [MIT License](LICENSE): use it, change it and share it, and keep the notice.
  That does not cover the data, photos and model below, which have their own terms.
- Contains information from [Traffic Images](https://data.gov.sg/collections/354/view) by the Land Transport
  Authority, accessed from data.gov.sg since 24 December 2026 and made available under the terms of the
  [Open Data Licence version 1.0](https://data.gov.sg/open-data-licence). This project is not run or endorsed
  by LTA, ICA or the Singapore Government. The pictures in `docs/` contain one LTA camera photo.
- [YOLOX](https://github.com/Megvii-BaseDetection/YOLOX) by Megvii, Apache License 2.0. Its weights are
  downloaded when the workflow runs, not copied here.
