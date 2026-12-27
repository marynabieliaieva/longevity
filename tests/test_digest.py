import json
import os
import re
import stat
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import digest as d  # noqa: E402

LANCET = {"id": "lancet", "name": "The Lancet", "ta": ["Lancet"], "home": "https://x.org"}
TOPICS = [{"id": "birth", "name": "Роды", "about": "О.", "query": "birth[ti]"},
          {"id": "supplements", "name": "Добавки", "about": "О.", "query": "vitamin[ti]"}]
CFG = {"topics": TOPICS, "active": [LANCET, {**LANCET, "id": "bjd", "ta": ["Br J Dermatol"], "topics": ["cosmetics"]}]}


def article(pmid, ta="Lancet", ptype="Journal Article", pmc="", abstract="We followed 1240 women; hazard ratio 0·57 (57.5%). " * 8):
    return f"""<PubmedArticle><MedlineCitation><PMID Version="1">{pmid}</PMID><Article><Journal><Title>J</Title></Journal>
<ArticleTitle>Trial of <i>vitamin</i> D {pmid}.</ArticleTitle><Abstract><AbstractText Label="METHODS">{abstract}</AbstractText></Abstract>
<AuthorList><Author><LastName>Doe</LastName><ForeName>Ann</ForeName></Author><Author><CollectiveName>D Group</CollectiveName></Author></AuthorList>
<PublicationTypeList><PublicationType UI="D1">{ptype}</PublicationType></PublicationTypeList>
<ArticleDate DateType="Electronic"><Year>2026</Year><Month>12</Month><Day>05</Day></ArticleDate></Article>
<MedlineJournalInfo><MedlineTA>{ta}</MedlineTA></MedlineJournalInfo></MedlineCitation>
<PubmedData><ArticleIdList><ArticleId IdType="doi">10.1016/S0140-6736(26)0{pmid}</ArticleId>{f'<ArticleId IdType="pmc">{pmc}</ArticleId>' if pmc else ''}</ArticleIdList>
<ReferenceList><Reference><ArticleIdList><ArticleId IdType="pmc">PMC999</ArticleId></ArticleIdList></Reference></ReferenceList></PubmedData></PubmedArticle>"""


def pubmed(*a):
    return ('<?xml version="1.0" ?><!DOCTYPE PubmedArticleSet PUBLIC "-//NLM//DTD PubMedArticle//EN" "https://dtd.nlm.nih.gov/x.dtd">'
            f'<PubmedArticleSet>{"".join(a)}</PubmedArticleSet>')


class Parsing(unittest.TestCase):
    def parse(self, *a):
        return d.parse_pubmed(pubmed(*a), d.journal_map(CFG["active"]))

    def test_fields(self):
        i, = self.parse(article(1, ptype="Randomized Controlled Trial"))
        self.assertEqual((i["id"], i["title"], i["date"], i["design"], i["authors"], i["source"]),
                         ("pm1", "Trial of vitamin D 1", "2026-12-05", "rct", ["Ann Doe", "D Group"], "lancet"))
        self.assertEqual(i["url"], "https://doi.org/10.1016/S0140-6736(26)01")
        self.assertIn("0.57", i["abstract"])  # дробь Lancet с точкой посередине
        self.assertEqual(i["pmc"], "")  # номер из списка литературы — чужой

    def test_journal_name(self):
        for a, b in (("Climacteric : the journal of the International Menopause Society", "Climacteric"), ("Lancet (London, England)", "Lancet"),
                     ("JAMA network open", "JAMA Network Open"), ("The lancet. Healthy longevity", "The Lancet. Healthy Longevity"),
                     ("BMJ (Clinical research ed.)", "BMJ"), ("Annals of internal medicine", "Annals of Internal Medicine")):
            self.assertEqual(d.journal(a), b)

    def test_open_text_link(self):
        self.assertEqual(self.parse(article(1, pmc="PMC77"))[0]["url"], "https://pmc.ncbi.nlm.nih.gov/articles/PMC77/")

    def test_only_listed_journals_and_real_studies(self):
        got = self.parse(article(1, ta="J Unknown"), article(2, ptype="Letter"), article(3, ptype="Retracted Publication"),
                         article(4, abstract="Short"), article(5))
        self.assertEqual([i["id"] for i in got], ["pm5"])

    def test_entities_are_refused(self):
        with self.assertRaises(ValueError):
            d.parse_xml('<!DOCTYPE a [<!ENTITY x "y">]><a>&x;</a>')

    def test_body_without_references(self):
        self.assertEqual(d.body_text("<r><article><body><sec><title>M</title><p>A <b>b</b></p></sec></body><back><p>Ref</p></back></article></r>"), "M A b")
        self.assertEqual(d.body_text("<r><article><front/></article></r>"), "")


class Search(unittest.TestCase):
    def test_query_uses_only_journals_of_the_topic(self):
        seen = {}
        def fake(url, p, **k):
            seen.update(p)
            return json.dumps({"esearchresult": {"idlist": ["5"]}})
        with mock.patch.object(d, "get", fake):
            self.assertEqual(d.search(TOPICS[0], CFG["active"], 14), ["5"])
        self.assertIn('"Lancet"[ta]', seen["term"])
        self.assertNotIn("Dermatol", seen["term"])
        self.assertEqual(seen["reldate"], 14)

    def test_broken_topic_does_not_stop_the_day(self):
        def fake(url, p, **k):
            if "efetch" in url:
                return pubmed(*(article(i) for i in p["id"].split(",")))
            if "vitamin" in p["term"]:
                raise RuntimeError("503")
            return json.dumps({"esearchresult": {"idlist": ["5", "6"]}})
        with mock.patch.object(d, "get", fake), mock.patch.object(d.time, "sleep"), redirect_stdout(StringIO()):
            got, health = d.collect(CFG, {"items": {"pm6": "2026-12-25"}, "topics": {}})
        self.assertEqual([(i["id"], i["topics"]) for i in got], [("pm5", ["birth"])])
        self.assertEqual((health["birth"]["ok"], health["supplements"]["ok"]), (True, False))


class Numbers(unittest.TestCase):
    nums = d.source_numbers("In 2026 we followed 1,240 women (57.50%) aged 35-49, 735 of 861; 20000 births")

    def test_same_number_in_russian_notation(self):
        for s in ("1 240 женщин", "1240 женщин", "57,5%", "735 из 861", "35–49 лет", "20 000 родов", "в 3 раза"):
            self.assertEqual(d.ungrounded(s, self.nums), [], s)

    def test_invented_number_is_caught(self):
        for s in ("1 250 женщин", "58%", "57,6%", "в 12 раз"):
            self.assertTrue(d.ungrounded(s, self.nums), s)


FAKE = r'''#!/usr/bin/env python3
import json, sys
p = sys.stdin.read(); a = sys.argv
assert a[a.index("--tools") + 1] == "", "у модели не должно быть инструментов"
if "picks" in a[a.index("--json-schema") + 1]:
    o = {"picks": [{"n": n, "category": "birth", "is_research": True} for n in (0, 0, 99, 1, 2, 3) if "- birth:" in p] + [{"n": 3, "category": "supplements", "is_research": False}]}
else:
    o = {"is_research": True, "design": "observational", "title_ru": "Название", "gist": "Вывод.", "what": "Что.", "why": "Зачем.", "how": ["1 240 женщин.", "888 женщин."],
         "results": [{"head": "Риск", "text": "0,57."}, {"head": "Рост", "text": "На 999%."}], "nuances": ["Хуже на 777%."],
         "limits": [], "outcome": "Итог.", "practice": "Совет.", "terms": []}
print(json.dumps({"is_error": False, "structured_output": o}))
'''


class WholeRun(unittest.TestCase):
    def test_day_is_written_and_invented_number_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            (t / "bin").mkdir()
            c = t / "bin" / "claude"
            c.write_text(FAKE)
            c.chmod(c.stat().st_mode | stat.S_IEXEC)
            data = t / "data"
            d.save(data / "sources.json", CFG)
            today = d.datetime.now(d.TZ).date().isoformat()

            def fetch(url, p, **k):
                if "esearch" in url:
                    return json.dumps({"esearchresult": {"idlist": ["1", "2", "3", "4"]}})
                if p["db"] == "pmc":
                    return "<r><body><p>" + "Study of 1240 women. " * 200 + "</p></body></r>"
                return pubmed(*(article(i, ptype="Randomized Controlled Trial" if i == "1" else "Journal Article", pmc="PMC7" if i == "1" else "")
                                for i in p["id"].split(",")))
            env = {"PATH": f"{t/'bin'}:{os.environ['PATH']}", "ANTHROPIC_API_KEY": "x"}
            with mock.patch.multiple(d, DATA=data, STATE=t / "seen.json", get=fetch), mock.patch.dict(os.environ, env), \
                    mock.patch.object(d.time, "sleep"), mock.patch.object(sys, "argv", ["digest"]):
                self.assertEqual(d.main(), 0)
                items = json.loads((data / "days" / f"{today}.json").read_text())["items"]
                self.assertEqual([i["id"] for i in items], ["pm1", "pm2", "pm3"])  # новая тема: не больше трёх
                self.assertEqual((items[0]["results"], items[0]["how"], items[0]["nuances"]),
                                 ([{"head": "Риск", "text": "0,57."}], ["1 240 женщин."], []))
                self.assertEqual([(i["design"], i["basis"]) for i in items], [("rct", "full"), ("observational", "abstract"), ("observational", "abstract")])
                self.assertEqual(d.main(), 0)  # повторный запуск не создаёт дублей
                ids = [i["id"] for i in json.loads((data / "days" / f"{today}.json").read_text())["items"]]
                self.assertEqual(len(ids), len(set(ids)))
            self.assertTrue(json.loads((data / "index.json").read_text())["health"]["birth"]["ok"])


class Shipped(unittest.TestCase):
    src = json.loads((d.DATA / "sources.json").read_text("utf-8"))

    def test_sources(self):
        topics = {t["id"] for t in self.src["topics"]}
        for s in self.src["active"]:
            self.assertTrue(s["ta"] and s["home"].startswith("https://") and set(s.get("topics", [])) <= topics, s["id"])
        names = [d.norm(t) for s in self.src["active"] for t in s["ta"]]
        self.assertEqual(len(names), len(set(names)))
        for t in self.src["topics"]:
            self.assertEqual((t["query"].count("("), t["query"].count('"') % 2), (t["query"].count(")"), 0), t["id"])
        app = (d.ROOT / "site" / "app.js").read_text("utf-8")
        for k in topics | set(d.DESIGNS):
            self.assertRegex(app, rf"\b{k}: ")

    def test_days(self):
        ids, topics = {s["id"] for s in self.src["active"]}, {t["id"] for t in self.src["topics"]}
        for p in (d.DATA / "days").glob("*.json"):
            for i in json.loads(p.read_text("utf-8"))["items"]:
                self.assertIn(i["source"], ids)
                self.assertIn(i["category"], topics)
                self.assertIn(i["design"], d.DESIGNS)
                self.assertTrue(i["url"].startswith("https://") and i["gist"] and re.fullmatch(r"pm\d+", i["id"]))
                self.assertTrue(i["results"] and all(r["head"] and r["text"] for r in i["results"]))


if __name__ == "__main__":
    unittest.main()
