#!/usr/bin/env python3
"""Fetch the laws in the 社労士 (labor and social security attorney) exam scope from e-Gov Law API v2 and generate static JSON for the app.

Output (data/):
  index.json            subjects → law list, revision dates, change counts
  laws/<law_id>.json    current text (chapter → article → paragraph), number/deadline cards
  changes.json          per-article diffs for the latest and upcoming amendments (old/new text)

Usage: python3 tools/build_data.py [--only 労働基準法]
Law text is not subject to copyright (Copyright Act Art. 13). Source: e-Gov法令検索 (Digital Agency)
"""
import argparse
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

API = "https://laws.e-gov.go.jp/api/2"
OUT = Path(__file__).resolve().parent.parent / "data"
UA = "sr-law-app-builder/0.1"
WAIT = 1.0  # don't overload e-Gov: 1 second between requests

SUBJECTS = [
    ("rouki", "労働基準法・労働安全衛生法", ["労働基準法", "労働安全衛生法"]),
    ("rousai", "労災保険法", ["労働者災害補償保険法"]),
    ("koyou", "雇用保険法", ["雇用保険法"]),
    ("choushu", "徴収法", ["労働保険の保険料の徴収等に関する法律"]),
    ("rouippan", "労務管理その他の労働に関する一般常識", [
        "労働契約法", "労働組合法", "最低賃金法",
        "雇用の分野における男女の均等な機会及び待遇の確保等に関する法律",
        "育児休業、介護休業等育児又は家族介護を行う労働者の福祉に関する法律",
        "労働者派遣事業の適正な運営の確保及び派遣労働者の保護等に関する法律",
        "職業安定法",
        "労働施策の総合的な推進並びに労働者の雇用の安定及び職業生活の充実等に関する法律",
        "短時間労働者及び有期雇用労働者の雇用管理の改善等に関する法律",
        "高年齢者等の雇用の安定等に関する法律",
        "障害者の雇用の促進等に関する法律",
        "個別労働関係紛争の解決の促進に関する法律",
    ]),
    ("kenpo", "健康保険法", ["健康保険法"]),
    ("kounen", "厚生年金保険法", ["厚生年金保険法"]),
    ("kokunen", "国民年金法", ["国民年金法"]),
    ("shaippan", "社会保険に関する一般常識", [
        "国民健康保険法", "高齢者の医療の確保に関する法律", "介護保険法", "船員保険法",
        "確定給付企業年金法", "確定拠出年金法", "社会保険労務士法",
        "社会保険審査官及び社会保険審査会法", "児童手当法",
    ]),
]


def get(path, **params):
    url = f"{API}/{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                data = json.load(r)
            time.sleep(WAIT)
            return data
        except Exception as e:  # network/temporary errors: back off and retry
            if attempt == 3:
                raise
            print(f"  retry {attempt + 1}: {e}", file=sys.stderr)
            time.sleep(2 ** (attempt + 1))


def find_law(title):
    """Return law_id of the Act whose title matches exactly"""
    res = get("laws", law_title=title, law_type="Act", limit=50)
    for x in res.get("laws", []):
        ri = x.get("current_revision_info") or x.get("revision_info") or {}
        if ri.get("law_title") == title and ri.get("repeal_status") in (None, "None"):
            return x["law_info"]["law_id"]
    raise LookupError(f"Law not found: {title}")


# ---------- text extraction ----------
SKIP = {"Rt", "ArticleCaption", "ArticleTitle", "ParagraphNum"}


def text(node):
    """Join a node's text in reading order (ruby readings are skipped)"""
    if isinstance(node, str):
        return node
    if node.get("tag") in SKIP:
        return ""
    return "".join(text(c) for c in node.get("children", []))


def child(node, tag):
    return next((c for c in node.get("children", []) if isinstance(c, dict) and c["tag"] == tag), None)


def items_text(node, depth=0):
    """Item / Subitem1.. lines"""
    lines = []
    for c in node.get("children", []):
        if isinstance(c, dict) and (c["tag"] == "Item" or c["tag"].startswith("Subitem")) and not c["tag"].endswith(("Title", "Sentence")):
            title = next((text(x) for x in c["children"] if isinstance(x, dict) and x["tag"].endswith("Title")), "")
            sent = next((text(x) for x in c["children"] if isinstance(x, dict) and x["tag"].endswith("Sentence")), "")
            lines.append("　" * depth + f"{title}　{sent}".strip())
            lines.extend(items_text(c, depth + 1))
    return lines


def article_obj(a):
    paras = []
    for p in a.get("children", []):
        if not isinstance(p, dict) or p["tag"] != "Paragraph":
            continue
        sent = child(p, "ParagraphSentence")
        body = text(sent) if sent else ""
        extra = items_text(p)
        # Paragraph-level tables etc.
        for c in p["children"]:
            if isinstance(c, dict) and c["tag"] in ("TableStruct", "List", "StyleStruct"):
                extra.append(text(c))
        paras.append({"num": p.get("attr", {}).get("Num", ""), "text": "\n".join([body] + extra).strip()})
    cap = child(a, "ArticleCaption")
    ttl = child(a, "ArticleTitle")
    return {
        "num": a.get("attr", {}).get("Num", ""),
        "title": text_all(ttl),
        "caption": text_all(cap).strip("（）()"),
        "paragraphs": paras,
    }


def text_all(node):
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    return "".join(text_all(c) for c in node.get("children", []) if not (isinstance(c, dict) and c["tag"] == "Rt"))


def walk_main(main):
    """MainProvision → [{title, articles}] (Part/Chapter/Section are flattened to chapter level)"""
    chapters = []

    def visit(n, heading):
        for c in n.get("children", []):
            if not isinstance(c, dict):
                continue
            t = c["tag"]
            if t == "Article":
                if not chapters or chapters[-1]["title"] != heading:
                    chapters.append({"title": heading, "articles": []})
                chapters[-1]["articles"].append(article_obj(c))
            elif t in ("Part", "Chapter", "Section", "Subsection", "Division"):
                ttl = next((text_all(x) for x in c["children"] if isinstance(x, dict) and x["tag"].endswith("Title")), "")
                h = ttl if t in ("Part", "Chapter") else (heading.split(" / ")[0] + " / " + ttl if heading else ttl)
                visit(c, h)
            elif t == "Paragraph":  # laws with paragraphs only, no articles
                chapters.append({"title": heading or "本則", "articles": [{"num": "1", "title": "", "caption": "", "paragraphs": [{"num": "1", "text": text(c)}]}]})

    visit(main, "")
    for ch in chapters:
        ch["title"] = ch["title"] or "本則"
    return chapters


def parse_law(data):
    ft = data["law_full_text"]
    body = child(ft, "LawBody")
    main = child(body, "MainProvision")
    return walk_main(main)


# ---------- numbers / deadlines cards ----------
NUM = r"[〇一二三四五六七八九十百千]+"
PATTERNS = [
    rf"{NUM}(?:日|週間|箇月|か月|月|年)(?:以内|以上|以下|前|後|を超え|未満|間)?",
    rf"{NUM}分の{NUM}",
    rf"百分の{NUM}",
    rf"{NUM}歳",
    rf"{NUM}人(?:以上|未満|以下)?",
    rf"{NUM}時間",
]
NUM_RE = re.compile("|".join(PATTERNS))


def number_cards(chapters, limit_per_article=3):
    cards = []
    for ch in chapters:
        for a in ch["articles"]:
            seen = 0
            for p in a["paragraphs"]:
                for m in NUM_RE.finditer(p["text"]):
                    s = max(0, m.start() - 40)
                    e = min(len(p["text"]), m.end() + 20)
                    cards.append({
                        "article": a["num"], "title": a["title"], "caption": a["caption"], "para": p["num"],
                        "answer": m.group(0),
                        "context": p["text"][s:m.start()] + "【　　】" + p["text"][m.end():e],
                    })
                    seen += 1
                    if seen >= limit_per_article:
                        break
                if seen >= limit_per_article:
                    break
    return cards


# ---------- amendment diffs ----------
def flat_articles(chapters):
    return {a["num"]: a for ch in chapters for a in ch["articles"]}


def art_text(a):
    return "\n".join(p["text"] for p in a["paragraphs"]) if a else ""


def diff_articles(old_ch, new_ch):
    old, new = flat_articles(old_ch), flat_articles(new_ch)
    out = []
    for num in list(dict.fromkeys(list(old) + list(new))):
        o, n = old.get(num), new.get(num)
        ot, nt = art_text(o), art_text(n)
        if ot == nt:
            continue
        kind = "added" if not o else "deleted" if not n else "changed"
        if kind == "changed" and "削除" == nt.strip():
            kind = "deleted"
        a = n or o
        out.append({"article": num, "title": a["title"], "caption": a["caption"], "kind": kind, "old": ot, "new": nt})
    return out


def rev_summary(r):
    return {
        "revision_id": r["law_revision_id"],
        "status": r.get("current_revision_status"),
        "enforcement_date": r.get("amendment_enforcement_date"),
        "promulgate_date": r.get("amendment_promulgate_date"),
        "amendment_title": (r.get("amendment_law_title") or "").strip(),
        "amendment_num": r.get("amendment_law_num"),
    }


def sanity_check(index):
    """Stop distribution when the e-Gov response looks broken (missing laws, sharp drop in article count)"""
    expected = sum(len(t) for _, _, t in SUBJECTS)
    got = {l["law_id"]: l for s in index["subjects"] for l in s["laws"]}
    if len(got) != expected:
        sys.exit(f"sanity: law count {len(got)} != {expected}")
    prev = OUT / "index.json"
    if prev.exists():
        old = {l["law_id"]: l for s in json.loads(prev.read_text(encoding="utf-8"))["subjects"] for l in s["laws"]}
        for lid, l in got.items():
            o = old.get(lid)
            if o and l["article_count"] < o["article_count"] * 0.8:
                sys.exit(f"sanity: {l['title']} articles {o['article_count']} -> {l['article_count']}")


def build(only=None):
    (OUT / "laws").mkdir(parents=True, exist_ok=True)
    index = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "source": "e-Gov法令検索（デジタル庁） https://laws.e-gov.go.jp/", "subjects": []}
    changes = []
    for sid, sname, titles in SUBJECTS:
        subj = {"id": sid, "name": sname, "laws": []}
        for title in titles:
            if only and title not in only:
                continue
            print(f"[{sname}] {title}", file=sys.stderr)
            law_id = find_law(title)
            revs = [rev_summary(r) for r in get(f"law_revisions/{law_id}").get("revisions", [])]
            cur_i = next((i for i, r in enumerate(revs) if r["status"] == "CurrentEnforced"), None)
            if cur_i is None:
                print(f"  no current revision: {title}", file=sys.stderr)
                continue
            cur = revs[cur_i]
            data = get(f"law_data/{cur['revision_id']}", law_full_text_format="json")
            ri = data["revision_info"]
            chapters = parse_law(data)
            law = {
                "law_id": law_id, "title": title, "abbrev": ri.get("abbrev") or "", "subject": sid,
                "law_num": data["law_info"]["law_num"], "revision": cur,
                "chapters": chapters, "number_cards": number_cards(chapters),
            }
            (OUT / "laws" / f"{law_id}.json").write_text(json.dumps(law, ensure_ascii=False), encoding="utf-8")

            # previous revision → current (latest amendment), current → nearest upcoming revision
            pairs = []
            if cur_i + 1 < len(revs):
                pairs.append(("latest", revs[cur_i + 1], cur))
            upcoming = [r for r in revs[:cur_i] if r["status"] == "UnEnforced"]
            if upcoming:
                pairs.append(("upcoming", cur, upcoming[-1]))  # revs are newest-first → last item is the nearest
            law_changes = 0
            for kind, a, b in pairs:
                a_ch = chapters if a is cur else parse_law(get(f"law_data/{a['revision_id']}", law_full_text_format="json"))
                b_ch = chapters if b is cur else parse_law(get(f"law_data/{b['revision_id']}", law_full_text_format="json"))
                diffs = diff_articles(a_ch, b_ch)
                law_changes += len(diffs)
                changes.append({"law_id": law_id, "law_title": title, "subject": sid, "kind": kind,
                                "enforcement_date": b["enforcement_date"], "amendment_title": b["amendment_title"],
                                "amendment_num": b["amendment_num"], "articles": diffs})
            subj["laws"].append({
                "law_id": law_id, "title": title, "abbrev": law["abbrev"], "law_num": law["law_num"],
                "enforcement_date": cur["enforcement_date"], "article_count": sum(len(c["articles"]) for c in chapters),
                "revisions": revs[:8], "changed_articles": law_changes,
            })
        if subj["laws"]:
            index["subjects"].append(subj)
    changes.sort(key=lambda c: c["enforcement_date"] or "", reverse=True)
    if only:  # partial build: don't overwrite the full-build index/changes
        return
    sanity_check(index)
    # If the content is unchanged, keep the previous generated_at (no pointless weekly commits)
    prev = OUT / "index.json"
    if prev.exists():
        old = json.loads(prev.read_text(encoding="utf-8"))
        old_changes = json.loads((OUT / "changes.json").read_text(encoding="utf-8")).get("changes")
        if old.get("subjects") == index["subjects"] and old_changes == changes:
            index["generated_at"] = old["generated_at"]
    prev.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "changes.json").write_text(json.dumps({"generated_at": index["generated_at"], "changes": changes},
                                                 ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", help="Build only these law titles (for testing)")
    build(ap.parse_args().only)
