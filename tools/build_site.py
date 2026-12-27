#!/usr/bin/env python3
"""Build the free web pages (one page per article, per law, and an
amendments page) from data/. Output is static HTML for GitHub Pages.

Pages are deterministic: they only change when data/ changes, so the
weekly workflow commits nothing on quiet weeks.

Usage: python3 tools/build_site.py
"""
import html
import json
import os
import re
import shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
BASE = "https://kumaryoriv-ai.github.io/sr-law-data/"
APP_NAME = "社労士法令辞典"
APP_URL = ""  # App Store URL, set after release

e = html.escape

CSS = """/* Design spec: docs/design-system.md in the app repository. One 4px spacing scale, Apple type ramp,
   M3 breakpoints (600 / 840 / 1200). Do not use spacing values outside --space-*. */
:root{color-scheme:light dark;
--space-1:4px;--space-2:8px;--space-3:12px;--space-4:16px;--space-5:20px;--space-6:24px;--space-8:32px;--space-10:40px;--space-12:48px;--space-16:64px;
--radius-s:8px;--radius-m:12px;--radius-l:16px;--radius-pill:999px;
--text-large:34px;--text-title1:28px;--text-title2:22px;--text-title3:20px;--text-body:17px;--text-callout:16px;--text-subhead:15px;--text-footnote:13px;--text-caption:12px;
--margin:var(--space-4);--measure:720px;--tap:44px;
--bg:light-dark(#fff,#141518);--ink:light-dark(#16181c,#ecebe6);--sub:light-dark(#5d6068,#a3a39c);
--plane:light-dark(#efede7,#1f2125);--line:light-dark(#dcd9d1,#33353a);
--accent:light-dark(#b5321a,#ff7a5c);--accent-fill:#b5321a;--on-accent:#fff}
@media (min-width:600px){:root{--margin:var(--space-6)}}
@media (min-width:840px){:root{--margin:var(--space-8)}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:var(--text-body)/1.8 -apple-system,system-ui,"Hiragino Sans","Hiragino Kaku Gothic ProN",sans-serif;-webkit-text-size-adjust:100%}
main{max-width:calc(var(--measure) + 2 * var(--margin));margin:0 auto;padding:var(--space-5) var(--margin) var(--space-12)}
a{color:var(--accent);text-underline-offset:.2em}
a:focus-visible{outline:2px solid var(--accent);outline-offset:2px;border-radius:var(--radius-s)}
header.top{border-bottom:1px solid var(--line)}
header.top div{max-width:calc(var(--measure) + 2 * var(--margin));margin:0 auto;padding:0 var(--margin);display:flex;gap:var(--space-4);align-items:center;flex-wrap:wrap;min-height:var(--space-12)}
header.top a{color:var(--ink);text-decoration:none;display:inline-flex;align-items:center;min-height:var(--tap)}
header.top .brand{font-weight:700}header.top .brand span{color:var(--accent)}
nav.crumb{font-size:var(--text-footnote);color:var(--sub)}nav.crumb a{color:var(--sub)}
h1{font-size:var(--text-title1);line-height:1.4;margin:var(--space-3) 0}
h2{font-size:var(--text-title3);line-height:1.5;margin:var(--space-8) 0 var(--space-2);padding-bottom:var(--space-1);border-bottom:1px solid var(--line)}
h3{font-size:var(--text-body);margin:var(--space-6) 0 var(--space-2)}
p{margin:var(--space-3) 0}
.cap{color:var(--sub);font-size:var(--text-subhead)}.para{margin:var(--space-3) 0}.pn{color:var(--sub);margin-right:var(--space-2)}
ul.arts{list-style:none;padding:0;margin:0}
ul.arts li{display:flex;align-items:center;flex-wrap:wrap;gap:var(--space-2);min-height:var(--tap);padding:var(--space-2) 0;border-bottom:1px solid var(--line)}
@media (min-width:840px){ul.arts.cols{display:grid;grid-template-columns:1fr 1fr;column-gap:var(--space-6)}}
.badge{display:inline-block;font-size:var(--text-caption);line-height:1.6;padding:0 var(--space-2);border-radius:var(--radius-pill);background:var(--accent-fill);color:var(--on-accent);font-weight:700}
.cta{background:var(--plane);border-radius:var(--radius-m);padding:var(--space-4);margin:var(--space-8) 0}.cta b{color:var(--accent)}
.topic dt{font-weight:700;margin-top:var(--space-3)}.topic dd{margin:0}
.pager{display:flex;justify-content:space-between;gap:var(--space-3);margin-top:var(--space-6);font-size:var(--text-subhead)}
.pager a{display:inline-flex;align-items:center;min-height:var(--tap)}
table{width:100%;border-collapse:collapse}
th,td{text-align:left;vertical-align:top;padding:var(--space-3) var(--space-2);border-bottom:1px solid var(--line)}
th{width:32%;font-weight:700}
@media (max-width:599px){th,td{display:block;width:auto;border:0;padding:var(--space-1) 0}tr{display:block;padding:var(--space-3) 0;border-bottom:1px solid var(--line)}}
footer{font-size:var(--text-caption);color:var(--sub);border-top:1px solid var(--line);margin-top:var(--space-8);padding-top:var(--space-3)}
footer nav{display:flex;flex-wrap:wrap;column-gap:var(--space-4);margin-top:var(--space-2)}footer nav a{display:inline-flex;align-items:center;min-height:var(--tap)}
@media (prefers-reduced-motion:reduce){*{scroll-behavior:auto!important;transition:none!important;animation:none!important}}"""


def slug(num):
    return re.sub(r"[^0-9_]", "-", num)


def page(path, title, desc, body, crumbs=()):
    depth = path.count("/")
    up = "../" * depth
    crumb = ""
    if crumbs:
        parts = [f'<a href="{up}index.html">トップ</a>'] + [
            f'<a href="{up}{href}">{e(t)}</a>' if href else e(t) for t, href in crumbs]
        crumb = '<nav class="crumb">' + " › ".join(parts) + "</nav>"
    app = (f'<a href="{e(APP_URL)}">App Storeで入手</a>' if APP_URL else "iOSアプリは近日公開予定です。")
    doc = f"""<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title><meta name="description" content="{e(desc)}">
<link rel="canonical" href="{BASE}{path}">
<meta property="og:type" content="website"><meta property="og:site_name" content="{APP_NAME}">
<meta property="og:title" content="{e(title)}"><meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{BASE}{path}"><meta property="og:image" content="{BASE}icon.png">
<meta name="twitter:card" content="summary"><link rel="icon" href="{up}icon.png">
<link rel="stylesheet" href="{up}site.css"></head>
<body><header class="top"><div><a class="brand" href="{up}index.html">社労士<span>法令</span>辞典</a>
<a href="{up}laws/index.html">条文</a><a href="{up}changes.html">法改正</a></div></header>
<main>{crumb}{body}
<div class="cta">マーカーと見え消し、ピックアップ問題、忘却曲線での復習、すべての改正の新旧対照は<b>アプリ版</b>で（1週間無料、その後月額500円・年額4,800円）。{app}</div>
<footer>出典：<a href="https://laws.e-gov.go.jp/">e-Gov法令検索</a>の法令データ（公共データ利用規約 第1.0版）をもとに編集・加工して作成しています。国や行政機関が作成したものではありません。
非公式の学習用の情報で、法的助言ではありません。附則と政令・省令は含みません。最終的な確認は原文で行ってください。
<nav><a href="{up}support.html">サポート</a><a href="{up}privacy.html">プライバシーポリシー</a><a href="{up}tokushoho.html">特定商取引法に基づく表記</a></nav></footer>
</main></body></html>
"""
    out = os.path.join(ROOT, path)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(doc)
    return path


def art_body(a):
    ps = a.get("paragraphs") or []
    many = len(ps) > 1
    return "".join(
        f'<p class="para">{f"<span class=pn>{e(p.get("num") or "")}</span>" if many else ""}{e(p.get("text") or "")}</p>'
        for p in ps)


def art_label(a):
    return a["title"] + (f"（{a['caption']}）" if a.get("caption") else "")


def is_deleted(a):
    ps = a.get("paragraphs") or []
    return len(ps) == 1 and (ps[0].get("text") or "").strip() == "削除"


def main():
    with open(os.path.join(ROOT, "site.css"), "w", encoding="utf-8") as f:
        f.write(CSS + "\n")
    idx = json.load(open(os.path.join(DATA, "index.json"), encoding="utf-8"))
    changes = json.load(open(os.path.join(DATA, "changes.json"), encoding="utf-8"))["changes"]
    topics = [t for t in json.load(open(os.path.join(DATA, "topics.json"), encoding="utf-8"))["topics"]
              if t.get("status") == "reviewed"]

    changed = {}  # (law_id, article title) -> change
    for c in changes:
        for a in c.get("articles") or []:
            changed.setdefault((c["law_id"], a["title"]), c)

    shutil.rmtree(os.path.join(ROOT, "laws"), ignore_errors=True)
    urls = ["index.html", "laws/index.html", "changes.html", "support.html"]

    tree = []
    for s in idx["subjects"]:
        items = []
        for m in s["laws"]:
            lid = m["law_id"]
            if not re.fullmatch(r"[0-9A-Za-z]+", lid):
                continue
            law = json.load(open(os.path.join(DATA, "laws", f"{lid}.json"), encoding="utf-8"))
            arts = [a for ch in law["chapters"] for a in ch["articles"]]
            live = [a for a in arts if not is_deleted(a)]
            for i, a in enumerate(live):
                prev, nxt = (live[i - 1] if i else None), (live[i + 1] if i + 1 < len(live) else None)
                c = changed.get((lid, a["title"]))
                note = ""
                if c:
                    when = "施行予定" if c["kind"] == "upcoming" else "施行"
                    note = (f'<p class="cta">この条は<b>{e(c["enforcement_date"] or "")} {when}</b>の改正'
                            f'（{e(c["amendment_num"])}）で変わります。<a href="../../changes.html">改正の一覧へ</a></p>')
                pager = '<div class="pager">' + (
                    f'<a href="{slug(prev["num"])}.html">‹ {e(prev["title"])}</a>' if prev else "<span></span>") + (
                    f'<a href="{slug(nxt["num"])}.html">{e(nxt["title"])} ›</a>' if nxt else "<span></span>") + "</div>"
                text = " ".join(p.get("text") or "" for p in a.get("paragraphs") or [])
                body = (f'<h1>{e(law["title"])} {e(a["title"])}</h1>'
                        + (f'<p class="cap">（{e(a["caption"])}）</p>' if a.get("caption") else "")
                        + note + art_body(a) + pager)
                urls.append(page(f"laws/{lid}/{slug(a['num'])}.html",
                                 f"{law['title']} {art_label(a)}｜{APP_NAME}",
                                 f"{law['title']}{a['title']}の条文。{text[:90]}",
                                 body, [("条文", "laws/index.html"), (law["title"], f"laws/{lid}/index.html"), (a["title"], "")]))
            body = f'<h1>{e(law["title"])}</h1><p class="cap">{e(law.get("law_num") or "")}・{len(live)}条</p>'
            for ch in law["chapters"]:
                rows = "".join(
                    f'<li><a href="{slug(a["num"])}.html">{e(art_label(a))}</a>'
                    + ('<span class="badge">改正</span>' if (lid, a["title"]) in changed else "") + "</li>"
                    for a in ch["articles"] if not is_deleted(a))
                if rows:
                    body += (f'<h2>{e(ch["title"])}</h2>' if ch.get("title") else "") + f'<ul class="arts">{rows}</ul>'
            urls.append(page(f"laws/{lid}/index.html", f"{law['title']}の条文一覧｜{APP_NAME}",
                             f"{law['title']}の全条文を章ごとに掲載。改正された条には印を付けています。",
                             body, [("条文", "laws/index.html"), (law["title"], "")]))
            items.append(f'<li><a href="{lid}/index.html">{e(law["title"])}</a> <span class="cap">{len(live)}条</span></li>')
        tree.append(f'<h2>{e(s["name"])}</h2><ul class="arts cols">{"".join(items)}</ul>')
    page("laws/index.html", f"社労士試験の法令 条文一覧｜{APP_NAME}",
         "社会保険労務士試験の範囲の法律を科目ごとに掲載。e-Govの法令データをもとに毎週更新。",
         "<h1>条文一覧</h1>" + "".join(tree), [("条文", "")])

    # amendments page: reviewed topics in full, then every change as a list
    tby = {}
    for t in topics:
        tby.setdefault(t["amendment_num"], []).append(t)
    body = "<h1>法改正の一覧</h1><p class='cap'>施行予定と直近に施行された改正です。改正のポイントは内容を確認したものだけを載せています。</p>"
    for t in sorted(topics, key=lambda t: t.get("enforcement_date") or ""):
        src = "".join(f'<li><a href="{e(x["url"])}" rel="nofollow">{e(x["label"])}</a></li>' for x in t.get("sources") or []
                      if x.get("url", "").startswith("https://"))
        body += (f'<section class="topic"><h2>{e(t["title"])}</h2><p class="cap">{e(t.get("enforcement_date") or "")} 施行・{e(t["amendment_num"])}</p>'
                 f'<dl><dt>何が変わる</dt><dd>{e(t["what"])}</dd><dt>なぜ改正するのか</dt><dd>{e(t["why"])}</dd>'
                 f'<dt>試験のポイント</dt><dd>{e(t["exam"])}</dd></dl><ul class="cap">{src}</ul></section>')
    body += "<h2>改正された条の一覧</h2>"
    for c in sorted(changes, key=lambda c: c.get("enforcement_date") or "", reverse=True):
        arts = c.get("articles") or []
        if not arts:
            continue
        have = set(urls)
        links = "、".join(f'<a href="laws/{c["law_id"]}/{slug(a["article"])}.html">{e(a["title"])}</a>'
                         if f'laws/{c["law_id"]}/{slug(a.get("article") or "")}.html' in have
                         else e(a["title"]) + ("（新設予定）" if not a.get("old") else "") for a in arts[:40])
        more = f" ほか{len(arts) - 40}条" if len(arts) > 40 else ""
        body += (f'<p><b>{e(c["law_title"])}</b> <span class="cap">{e(c.get("enforcement_date") or "")}'
                 f'{"施行予定" if c["kind"] == "upcoming" else "施行"}・{e(c["amendment_num"])}</span><br>{links}{more}</p>')
    page("changes.html", f"社労士試験 法改正の一覧と改正ポイント｜{APP_NAME}",
         "社労士試験の範囲の法律の施行予定・直近の改正を一覧に。なぜ改正するのか、試験のポイントも解説。", body, [("法改正", "")])

    page("index.html", f"{APP_NAME}｜社労士試験の条文と法改正",
         "社会保険労務士試験の範囲の法律の条文と、施行予定・直近の法改正をまとめた学習サイト。e-Govの法令データをもとに毎週更新。",
         f"""<h1>社労士試験の条文と法改正を、ひとつに。</h1>
<p>社会保険労務士試験の範囲の{sum(len(s['laws']) for s in idx['subjects'])}法の条文と、施行予定・直近の法改正をまとめています。e-Govの法令データをもとに毎週自動で更新します。</p>
<ul><li><a href="laws/index.html">条文一覧（科目別）</a></li><li><a href="changes.html">法改正の一覧と改正ポイント</a></li></ul>""")

    with open(os.path.join(ROOT, "sitemap.xml"), "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n')
        f.write("".join(f"<url><loc>{BASE}{u}</loc></url>\n" for u in urls))
        f.write("</urlset>\n")
    with open(os.path.join(ROOT, "robots.txt"), "w", encoding="utf-8") as f:
        f.write(f"User-agent: *\nAllow: /\nSitemap: {BASE}sitemap.xml\n")
    print(f"pages: {len(urls)}")


if __name__ == "__main__":
    main()
