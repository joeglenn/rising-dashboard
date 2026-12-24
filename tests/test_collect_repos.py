# Copyright 2026 Joe Glenn
import base64
import json
import unittest
from datetime import date
from urllib.parse import unquote

from fake import Net, Reply
from rising import repos, stars
from rising.net import Client

TODAY = date(2026, 12, 24)
UP = [{"week": 1797724800, "days": [30, 30, 30, 30, 0, 0, 0]}, {"week": 1797120000, "days": [10] * 7}]
FLAT = [{"week": 1797724800, "days": [1, 1, 1, 1, 0, 0, 0]}, {"week": 1797120000, "days": [1] * 7}]


def item(n, stars=500, created="2026-11-01T00:00:00Z"):
    return {"full_name": n, "description": f"about {n}", "stargazers_count": stars, "created_at": created,
            "language": "Python", "archived": False, "fork": False, "forks_count": 20}


def health(talk=5):
    return {"data": {"repository": {"issues": {"totalCount": talk}, "pullRequests": {"totalCount": 0}, "releases": {"nodes": [{"tagName": "v1", "publishedAt": "2026-12-22T00:00:00Z"}]},
            "defaultBranchRef": {"target": {"history": {"nodes": [
                {"author": {"name": "A", "user": {"login": "a"}}}, {"author": {"name": "B", "user": None}},
                {"author": {"name": "A", "user": {"login": "a"}}}]}}}}}}


def readme(t):
    return {"content": base64.b64encode(t.encode()).decode()}


def client(extra=(), found=("a/up",), hn=(), trending='<h2 class="h3 lh-condensed"><a href="/a/up">x</a></h2>'):
    net = Net([*extra,
               ("search/repositories", {"items": [item(n) for n in found]}),
               ("hn.algolia.com", {"hits": [{"url": u, "title": "t"} for u in hn]}),
               ("community.frame.work/search", {"topics": []}),
               ("github.com/trending", trending),
               ("stargazers/history", UP), ("/readme", readme("docker compose up")),
               ("graphql", health())])
    c = Client("tok", opener=net, sleep=lambda s: net.slept.append(s))
    net.slept = []
    return c, net


class Http(unittest.TestCase):
    def test_reddit_is_refused(self):
        c, net = client()
        for u in ("https://www.reddit.com/r/StrixHalo/.rss", "https://old.reddit.com/", "https://reddit.com/x"):
            self.assertRaises(ValueError, c.text, u)
        self.assertEqual(net.asked, [])

    def test_retry_after_is_honoured(self):
        c, net = client([("example.com", [Reply("", 429, {"Retry-After": "3"}), Reply({"ok": 1})])])
        self.assertEqual(c.json("https://example.com/x"), {"ok": 1})
        self.assertEqual(net.slept, [3])

    def test_gives_up_after_three_tries(self):
        c, net = client([("example.com", Reply("", 503))])
        self.assertRaises(OSError, c.json, "https://example.com/x")
        self.assertEqual(len(net.asked), 3)

    def test_token_only_goes_to_github(self):
        seen = []
        net = Net([("", lambda r: seen.append((r.host, r.get_header("Authorization"))) or {})])
        c = Client("tok", opener=net)
        c.github("repos/a/b")
        c.json("https://huggingface.co/api/models")
        self.assertEqual(seen, [("api.github.com", "Bearer tok"), ("huggingface.co", None)])


class Repos(unittest.TestCase):
    def test_card_has_everything_the_page_shows(self):
        c, _ = client()
        r = repos.collect(c, [], TODAY)["ranked"]["halo"][0]
        self.assertEqual((r["n"], r["d7"], r["p7"], r["fit"], r["why"], r["authors"], r["released"], r["tag"], r["trending"]),
                         ("a/up", 150, 40, "runs", "Has a Docker setup", 2, "2026-12-22", "v1", True))

    def test_each_machine_gets_its_own_verdict(self):
        c, _ = client([("repos/a/up/readme", readme("Windows, needs an NVIDIA GPU"))])
        r = repos.collect(c, [], TODAY)["ranked"]
        self.assertEqual((r["halo"][0]["fit"], r["cuda"][0]["fit"]), ("no", "likely"))

    def test_hn_filter_is_encoded(self):
        c, net = client()
        repos.collect(c, [], TODAY)
        self.assertTrue(any("created_at_i%3E" in u for u in net.asked))
        self.assertFalse(any(">" in u for u in net.asked))

    def test_search_asks_for_the_right_repos(self):
        c, net = client()
        repos.collect(c, [], TODAY)
        q = [unquote(u) for u in net.asked if "search/repositories" in u]
        self.assertTrue(all("stars:50..10000" in x and "created:" in x for x in q))
        self.assertTrue(any("topic:godot" in x for x in q))

    def test_repo_over_10000_stars_excluded(self):
        c, _ = client([("api.github.com/repos/big/one|", item("big/one", 20000))][:0] +
                      [("repos/big/one/", UP), ("repos/big/one", item("big/one", 20000))], hn=["https://github.com/big/one"])
        self.assertEqual([r["n"] for r in repos.collect(c, [], TODAY)["ranked"]["halo"]], ["a/up"])

    def test_old_repo_allowed_only_from_leads(self):
        old = item("old/tool", 900, "2019-01-01T00:00:00Z")
        routes = [("repos/old/tool/stargazers", UP), ("repos/old/tool/readme", readme("linux")), ("repos/old/tool", old)]
        c, _ = client(routes)
        self.assertNotIn("old/tool", [r["n"] for r in repos.collect(c, [], TODAY)["ranked"]["halo"]])
        got = repos.collect(c, [{"repo": "old/tool", "why": "x"}], TODAY)["ranked"]["halo"]
        self.assertIn("old/tool", [r["n"] for r in got])

    def test_repo_under_50_new_stars_excluded(self):
        c, _ = client([("repos/a/slow/stargazers", FLAT)], found=("a/up", "a/slow"))
        self.assertEqual([r["n"] for r in repos.collect(c, [], TODAY)["ranked"]["halo"]], ["a/up"])

    def test_spike_is_left_out_with_its_reason(self):
        spike = [{"week": 1797724800, "days": [0, 900, 5, 5, 0, 0, 0]}, {"week": 1797120000, "days": [0] * 7}]
        c, _ = client([("repos/a/spike/stargazers", spike)], found=("a/up", "a/spike"))
        out = repos.collect(c, [], TODAY)
        self.assertEqual([(r["n"], r["why"]) for r in out["left_out"]], [("a/spike", "99% of its recent stars came in one day")])

    def test_fake_popular_repo_is_never_shown(self):
        fake = {**item("bad/toon-boom", 395), "forks_count": 0}
        c, _ = client([("search/repositories", {"items": [fake, item("a/up")]}), ("graphql|toon-boom", health(0))])
        out = repos.collect(c, [], TODAY)
        self.assertNotIn("bad/toon-boom", json.dumps(out))

    def test_trending_page_change_is_harmless(self):
        c, _ = client(trending="<html></html>")
        out = repos.collect(c, [], TODAY)
        self.assertFalse(out["ranked"]["halo"][0]["trending"])
        self.assertEqual(out["problems"], ["GitHub Trending couldn't be read"])

    def test_one_broken_repo_does_not_stop_the_rest(self):
        c, _ = client([("repos/a/bad/stargazers", Reply("", 422))], found=("a/bad", "a/up"))
        self.assertEqual([r["n"] for r in repos.collect(c, [], TODAY)["ranked"]["halo"]], ["a/up"])

    def test_missing_readme_is_unclear(self):
        c, _ = client([("repos/a/up/readme", Reply("", 404))])
        self.assertEqual(repos.collect(c, [], TODAY)["ranked"]["halo"][0]["fit"], "unclear")

    def test_forum_links_become_candidates(self):
        c, net = client([("community.frame.work/search", {"topics": [{"id": 7}]}),
                         ("community.frame.work/t/7", {"post_stream": {"posts": [
                             {"cooked": '<a href="https://github.com/f/orum/issues/3">x</a>'}]}}),
                         ("repos/f/orum/stargazers", UP), ("repos/f/orum/readme", readme("linux")), ("repos/f/orum", item("f/orum"))])
        got = {r["n"]: r["seen_on"] for r in repos.collect(c, [], TODAY)["ranked"]["halo"]}
        self.assertEqual(got["f/orum"], "Framework forum")


class Stars(unittest.TestCase):
    def test_stars_paginate(self):
        def page(n, more):
            return {"data": {"user": {"starredRepositories": {"pageInfo": {"hasNextPage": more, "endCursor": "CUR"}, "edges": [
                {"starredAt": "2026-12-01T00:00:00Z", "node": {
                    "nameWithOwner": n, "description": None, "stargazerCount": 5, "createdAt": "2020-01-01T00:00:00Z",
                    "pushedAt": None, "isArchived": False, "primaryLanguage": None,
                    "repositoryTopics": {"nodes": [{"topic": {"name": "x"}}]}, "latestRelease": None}}]}}}}
        net = Net([("graphql|CUR", page("c/d", False)), ("graphql", page("a/b", True))])
        rows = stars.collect(Client("t", opener=net), "someone")
        self.assertEqual([r["n"] for r in rows], ["a/b", "c/d"])
        self.assertEqual((rows[0]["p"], rows[0]["l"], rows[0]["r"], rows[0]["t"]), ("2020-01-01", "", [None, ""], ["x"]))

    def test_graphql_errors_are_not_silent(self):
        net = Net([("graphql", {"errors": [{"message": "bad token"}]})])
        with self.assertRaisesRegex(OSError, "bad token"):
            stars.collect(Client("t", opener=net), "someone")


if __name__ == "__main__":
    unittest.main()
