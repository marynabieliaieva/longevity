import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import BytesIO, StringIO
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


def reply(content, finish="stop"):
    return BytesIO(json.dumps({"model": "m/real", "usage": {"cost": 0.01}, "choices": [
        {"finish_reason": finish, "message": {"content": content}}]}).encode())


class Ask(unittest.TestCase):
    schema = {"type": "object", "required": ["a"], "properties": {
        "a": {"type": "array", "minItems": 1, "maxItems": 2, "items": {"type": "object", "properties": {}}}}}

    def run_ask(self, *answers):
        with mock.patch.object(d.urllib.request, "urlopen", side_effect=answers) as u, mock.patch.object(d.time, "sleep"), \
                mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "x"}):
            try:
                return d.ask("p", self.schema, "m/m"), u.call_count
            except RuntimeError as e:
                return str(e), u.call_count

    def test_bad_answers_are_retried(self):
        self.assertEqual(self.run_ask(reply('{"a": [1'), reply('{"a": []}'), reply('{"a": [1, 2, 3]}')), ({"a": [1, 2]}, 3))
        self.assertEqual(self.run_ask(reply('{"a": [1]}', "length"), TimeoutError(), reply('{"a": [1]}')), ({"a": [1]}, 3))

    def test_no_money_is_not_retried(self):
        err, calls = self.run_ask(d.urllib.error.HTTPError("u", 402, "x", {}, BytesIO(b"Insufficient credits")))
        self.assertIn("402 Insufficient credits", err)
        self.assertEqual(calls, 1)

    def test_schema_fits_every_provider(self):
        s = json.dumps(d.portable(d.SUMMARY_SCHEMA))
        self.assertNotIn("Items", s)
        self.assertEqual(s.count('"type": "object"'), s.count('"additionalProperties": false'))


def fake_model(req, timeout):
    """Вместо OpenRouter: проверяет запрос и отвечает заготовкой."""
    assert req.full_url == d.OPENROUTER and req.get_header("Authorization") == "Bearer x"
    q = json.loads(req.data)
    assert q["model"] == "@preset/default"
    assert "tools" not in q, "у модели не должно быть инструментов"
    if "picks" in q["response_format"]["json_schema"]["schema"]["properties"]:
        o = {"picks": [{"n": n, "category": "birth", "is_research": True} for n in (0, 0, 99, 1, 2, 3)] + [{"n": 3, "category": "supplements", "is_research": False}]}
    else:
        o = {"is_research": True, "design": "observational", "title_ru": "Название", "gist": "Вывод.", "what": "Что.", "why": "Зачем.", "how": ["1 240 женщин.", "888 женщин."],
             "results": [{"head": "Риск", "text": "0,57."}, {"head": "Рост", "text": "На 999%."}], "nuances": ["Хуже на 777%."],
             "limits": [], "outcome": "Итог.", "practice": "Совет.", "terms": []}
    return reply(json.dumps(o))


class WholeRun(unittest.TestCase):
    def test_day_is_written_and_invented_number_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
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
            env = {"OPENROUTER_API_KEY": "x"}
            with mock.patch.multiple(d, DATA=data, STATE=t / "seen.json", get=fetch), mock.patch.dict(os.environ, env), \
                    mock.patch.object(d.time, "sleep"), mock.patch.object(sys, "argv", ["digest"]), \
                    mock.patch.object(d.urllib.request, "urlopen", fake_model):
                self.assertEqual(d.main(), 0)
                items = json.loads((data / "days" / f"{today}.json").read_text())["items"]
                self.assertEqual([i["id"] for i in items], ["pm1", "pm2", "pm3", "pm4"])  # число карточек не ограничено
                self.assertEqual((items[0]["results"], items[0]["how"], items[0]["nuances"]),
                                 ([{"head": "Риск", "text": "0,57."}], ["1 240 женщин."], []))
                self.assertEqual([(i["design"], i["basis"]) for i in items], [("rct", "full"), *[("observational", "abstract")] * 3])
                self.assertEqual(d.main(), 0)  # повторный запуск не создаёт дублей
                ids = [i["id"] for i in json.loads((data / "days" / f"{today}.json").read_text())["items"]]
                self.assertEqual(len(ids), len(set(ids)))
            self.assertTrue(json.loads((data / "index.json").read_text())["health"]["birth"]["ok"])


class Memory(unittest.TestCase):
    long = "A randomised trial of something with a long title"

    def test_known_title_is_not_read_again(self):
        c = lambda i, t: {"id": i, "title": t}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(d, "DATA", Path(tmp)):
            d.save(Path(tmp) / "days" / "2026-12-01.json", {"day": "x", "items": [c("a", self.long), c("b", "Heart failure")]})
            seen = {"items": {}}
            got = d.drop_known([c("1", self.long.upper() + "."), c("2", "Heart failure"), c("3", self.long + " two"),
                                c("4", self.long + " two")], seen, "2026-12-30")
        self.assertEqual(([i["id"] for i in got], set(seen["items"])), (["2", "3"], {"1", "4"}))

    def test_crash_keeps_what_was_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            cands = [{"id": str(n), "title": f"{self.long} {n}", "topics": ["birth"]} for n in (1, 2)]
            d.save(t / "sources.json", CFG)
            with mock.patch.multiple(d, DATA=t, STATE=t / "seen.json", collect=lambda *a: (cands, {"birth": {"ok": True}}),
                                     pick=lambda part, *a: part, summarize=mock.Mock(side_effect=[cands[0], KeyboardInterrupt])), \
                    mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "x"}), mock.patch.object(sys, "argv", ["digest"]), \
                    redirect_stdout(StringIO()), self.assertRaises(KeyboardInterrupt):
                d.main()
            seen = json.loads((t / "seen.json").read_text("utf-8"))["items"]
            day = json.loads(next((t / "days").glob("*.json")).read_text("utf-8"))["items"]
        self.assertEqual(([i["id"] for i in day], "1" in seen, "2" in seen), (["1"], True, False))


class NewTopic(unittest.TestCase):
    def test_unread_year_of_a_new_topic_comes_back_tomorrow(self):
        cands = [{"id": f"pm{n}", "title": "T", "topics": [t]} for n, t in enumerate(("birth", "supplements"))]
        health = {t: {"ok": True, "found": 1} for t in ("birth", "supplements")}

        def summarize(it, model):
            if it["id"] == "pm1":
                raise RuntimeError("limit")
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            d.save(t / "sources.json", CFG)
            with mock.patch.multiple(d, DATA=t, STATE=t / "seen.json", collect=lambda *a: (cands, health),
                                     pick=lambda part, *a: part, summarize=summarize), \
                    mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "x"}), mock.patch.object(sys, "argv", ["digest"]), \
                    redirect_stdout(StringIO()):
                self.assertEqual(d.main(), 0)
            self.assertEqual(set(json.loads((t / "seen.json").read_text("utf-8"))["topics"]), {"birth"})

    def test_diseases_are_real_topics(self):
        self.assertLessEqual(set(d.DISEASES), {t["id"] for t in Shipped.src["topics"]})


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
