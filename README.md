# sr-law-data

Law data for "社労士 条文・法改正ナビ". It fetches the laws in the 社労士 exam scope (29 laws) from the e-Gov Law API v2 and publishes the article text, amendment diffs, and number/deadline cards as static JSON.

- `tools/build_data.py`: data generation script (Python 3 standard library only)
- `data/index.json`: subjects → laws, revision dates
- `data/laws/<law_id>.json`: current text (chapter → article → paragraph) and number cards
- `data/changes.json`: per-article diffs for the latest and upcoming amendments
- `data/topics.json`: amendment topics (hand-written background notes; only `reviewed` entries appear in the app)
- `.github/workflows/update-data.yml`: weekly automatic update (sanity checked before publishing)

Published URL (GitHub Pages): `https://kumaryoriv-ai.github.io/sr-law-data/data/`

## Source and terms of use
出典：e-Gov法令検索（https://laws.e-gov.go.jp/）の法令データをもとに編集・加工して作成（公共データ利用規約 PDL1.0）。
This data is not created by the Japanese government or any of its ministries. The diffs are a machine comparison at the article level and exclude supplementary provisions and cabinet/ministerial orders. Always confirm against the official gazette (官報) and the original text on e-Gov.

## Free web pages

`tools/build_site.py` turns `data/` into static pages: one per article
(`laws/<law_id>/<article>.html`), one per law, an amendments page
(`changes.html`, showing only topics with status `reviewed`), plus
`sitemap.xml`. The weekly workflow rebuilds them after the data.
