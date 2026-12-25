"""Synthetic publication contracts. No game files, listener, network, or browser."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from unittest.mock import MagicMock
from urllib.parse import quote

import pytest

from elden_rag.evaluation.public_pages import PublicPageError, check_public_pages

pytestmark = pytest.mark.synthetic_contract
BASE = "https://example.org/catalog"
ZH, EN = "zh-CN", "en"
GUIDE = "island-guide"
LABELS = {
    "eldenring": ("游戏原版", "Base Game"),
    "convergence": ("法魂 Mod（The Convergence）", "The Convergence Mod"),
    "the-hollow-throne": ("重回巅峰 Mod（The Hollow Throne）", "The Hollow Throne Mod"),
    GUIDE: ("海岛 · 玩法指南", "Ring × Island · Gameplay Guide"),
}
CITE = {"url": "https://manual.example.org/guide", "revision": "Notes 1.0"}
NS = 'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml"'


def _json(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False).encode()


def _link(path: str) -> str:
    return f'<a href="{path}">link</a>'


def _shell(labels, en, directory, home, path, heading, body, data):
    lang = EN if en else ZH
    suffix = "?lang=en" if en else ""
    title = f"{heading} | {labels[en]}"
    nav = _link(home) * 2 + "".join(_link(item + suffix) for item in directory.values())
    alt = BASE + path + ("" if en else "?lang=en")
    data["@context"] = "https://schema.org"
    return (f'<html lang="{lang}"><head><title>{title}</title><meta name="robots" content="index, follow">'
            f'<meta property="og:url" content="{BASE + path + suffix}"><meta property="og:title" content="{title}">'
            f'<link rel="canonical" href="{BASE + path + suffix}">'
            f'<link rel="alternate" href="{BASE + path}" hreflang="zh-CN">'
            f'<link rel="alternate" href="{BASE + path}?lang=en" hreflang="en">'
            f'<script type="application/ld+json">{json.dumps(data)}</script></head>'
            f'<header>{nav}{_link(alt)}</header><main>{labels[en]} v2<h1>{heading}</h1>{body}</main></html>').encode()


def _pages(pages, ds, directory, labels, key, path):
    for en, lang in enumerate((ZH, EN)):
        name = ("岛", "Island")[en]
        suffix = "?lang=en" if en else ""
        current = directory[ds] + suffix
        entry = path + suffix
        url = BASE + entry
        collection = {"@type": "CollectionPage", "@id": BASE + current, "url": BASE + current,
                      "version": "v2", "inLanguage": lang}
        listing = {"@type": "ItemList", "numberOfItems": 1, "itemListElement": [
            {"@type": "ListItem", "position": 1, "url": url, "name": name},
        ]}
        params = (["dataset=" + ds] if ds != "eldenring" else []) + (["lang=en"] if en else [])
        home = "/ui/" + ("?" + "&".join(params) if params else "")
        args = labels, en, directory, home
        pages[current] = _shell(
            *args, directory[ds], "Index", name + _link(entry), collection | {"mainEntity": listing},
        )
        article = {"@type": "Article", "@id": url + "#article", "url": url, "mainEntityOfPage": url,
                   "headline": name, "inLanguage": lang, "isPartOf": collection, "version": "v2"}
        body = "Cross the bridge." if en else "过桥。"
        if ds == GUIDE:
            article["citation"] = [{"@type": "CreativeWork", "url": CITE["url"],
                                    "version": CITE["revision"], "name": "manual.example.org"}]
            body += '<a rel="noreferrer" href="https://manual.example.org/guide">manual.example.org · Notes 1.0</a>'
        crumbs = {"@type": "BreadcrumbList", "itemListElement": [
            {"position": 1, "item": BASE + home}, {"position": 2, "item": BASE + current},
            {"position": 3, "name": name, "item": url},
        ]}
        pages[entry] = _shell(*args, path, name, body, {"@graph": [article, crumbs]})


def _pair(path: str) -> str:
    zh, en = BASE + path, BASE + path + "?lang=en"
    links = (f'<xhtml:link rel="alternate" hreflang="zh-CN" href="{zh}"/>'
             f'<xhtml:link rel="alternate" hreflang="en" href="{en}"/>')
    return "".join(f"<url><loc>{item}</loc>{links}</url>" for item in (zh, en))


def _site(with_guide=True):
    pages, spec, rows, index = {}, {"baseline": {}}, [], []
    llms = [f"[Link]({BASE}{p})" for p in ("/ui/", "/sitemap.xml", "/v1/datasets")]
    robots = ["User-agent: *", "Allow: /", f"Sitemap: {BASE}/sitemap.xml"]
    directory = {key: ("" if key == "eldenring" else "/datasets/" + key) + "/entries/"
                 for key in LABELS if key != GUIDE or with_guide}
    for ds, folder in directory.items():
        prefix = folder.removesuffix("/entries/")
        labels = LABELS[ds]
        identity = {"game": "eldenring", "dataset": ds, "release": "v2"}
        row = {"id": ds, "api_prefix": prefix, "release": identity, "available": True, "languages": [ZH, EN],
               "capabilities": {"catalog": True, "detail": True}, "label": labels[0], "label_en": labels[1],
               "scope": "excerpt"}
        if ds == "the-hollow-throne":
            row["languages"] = [ZH, "zh-Hant"]
        rows.append(row)
        key = f"er:weapon:{ds}-1"
        path = folder + quote(key, safe="")
        spec[ds] = {"total": 1, "detail": ["p5-test", "digest"]}
        if ds == GUIDE:
            spec[ds].update(entity_id=key, label=labels[0], publication={
                "identity": identity, "scope": "excerpt", "label_en": labels[1], "languages": [ZH, EN],
            })
        pages[prefix + "/v1/catalog"] = _json({
            "build_id": "p5-test", "total": 1, "limit": 100, "offset": 0,
            "items": [{"id": key, "name": "岛", "name_en": "Island"}],
        })
        pages[path.replace("/entries/", "/v1/entries/") + "/detail"] = _json({
            "build_id": "p5-test", "entry": {"entity_id": key, "name_zh": "岛", "name_en": "Island",
                                            "description": "过桥。", "subcategory": "mod_guide"},
            "sections": [{"kind": "overview", "source_refs": [CITE, CITE]}, {"kind": "evidence", "data": {
                "items": [{"language": "en", "owner_entity_id": key, "text": "Island\n\nCross the bridge."}],
            }}],
        })
        _pages(pages, ds, directory, labels, key, path)
        llms.append(f"[{labels[0]}]({BASE}{folder}) [{labels[1]}]({BASE}{folder}?lang=en) v2")
        robots.extend(f"Disallow: /catalog{prefix}/v1/{p}"
                      for p in ("feedback", "entry-feedback", "settings", "answer"))
        shard = f"/sitemap-{ds}.xml"
        index.append(f"<sitemap><loc>{BASE}{shard}</loc></sitemap>")
        ui = f"<url><loc>{BASE}/ui/</loc></url>" if not prefix else ""
        pages[shard] = f'<urlset {NS}>{ui}{_pair(folder)}{_pair(path)}</urlset>'.encode()
    pages["/sitemap.xml"] = f'<sitemapindex {NS}>{"".join(index)}</sitemapindex>'.encode()
    pages["/llms.txt"] = "\n".join(llms).encode()
    pages["/robots.txt"] = "\n".join(robots).encode()
    pages["/v1/datasets"] = _json({"default": "eldenring", "datasets": rows})
    return pages, spec


def _check(pages, spec):
    def read(path, body=None):
        assert path.startswith("/") and not path.startswith("//")
        assert body == ({"offset": 0, "limit": 100} if path.endswith("/v1/catalog") else None)
        return pages[path]

    return check_public_pages(read, spec, public_base_url=BASE, all_guides=True)


@pytest.mark.parametrize("with_guide", [False, True])
def test_three_libraries_and_selected_bilingual_guides(with_guide):
    result = _check(*_site(with_guide))
    assert result["sitemap_urls"] == 13 + 4 * with_guide
    assert result["sitemap_shards"] == 3 + with_guide
    assert sum(row["citations"] for row in result["datasets"].values()) == 2 * with_guide


@pytest.mark.parametrize("path,old,new,code", [
    ("/llms.txt", LABELS[GUIDE][1], GUIDE, "llms_label"),
    ("/llms.txt", "v2", "v20", "llms_release"),
    ("/robots.txt", "/v1/settings", "/v1/other", "robots"),
    ("/sitemap.xml", BASE, "https://external.example", "shard_location"),
    ("/sitemap-eldenring.xml", "hreflang=\"en\"", "hreflang=\"zz\"", "sitemap_hreflang"),
    ("/sitemap-eldenring.xml", "<urlset", "<!DOCTYPE x><urlset", "xml_format"),
    ("/sitemap-eldenring.xml", "/ui/", "/ui/?q=X", "unexpected_url"),
    ("/entries/", 'rel="canonical" href="', 'rel="canonical" href="wrong', "canonical_or_hreflang"),
    ("/entries/?lang=en", "Island", "Private", "directory_item"),
    ("/entries/", "v2<h1>", "registry.json<h1>", "private_metadata"),
    ("/datasets/island-guide/entries/er%3Aweapon%3Aisland-guide-1?lang=en",
     "Cross the bridge.", "Other", "guide_body"),
    ("/datasets/island-guide/entries/er%3Aweapon%3Aisland-guide-1",
     '"citation":', '"none":', "guide_citations"),
    ("/datasets/island-guide/entries/er%3Aweapon%3Aisland-guide-1",
     'href="https://manual', 'href="https://else', "guide_source_links"),
    ("/datasets/island-guide/v1/entries/er%3Aweapon%3Aisland-guide-1/detail",
     '"owner_entity_id": "er:', '"owner_entity_id": "other:', "guide_translation"),
    ("/datasets/island-guide/v1/catalog", "p5-test", "stale", "catalog_page"),
])
def test_rejects_publication_regressions(path, old, new, code):
    pages, spec = _site()
    assert old.encode() in pages[path]
    pages[path] = pages[path].replace(old.encode(), new.encode())
    with pytest.raises(PublicPageError, match=code):
        _check(pages, spec)


@pytest.mark.parametrize("path", ["/v1/datasets", "/llms.txt", "/robots.txt", "/sitemap.xml", "/entries/"])
def test_withdrawn_guide_must_disappear_everywhere(path):
    pages, active = _site(False)
    pages[path] = _site()[0][path]
    with pytest.raises(PublicPageError):
        _check(pages, active)


def test_guide_requires_two_source_languages_even_when_an_ordinary_mod_uses_chinese_fallback():
    pages, active = _site()
    data = json.loads(pages["/v1/datasets"])
    row = next(row for row in data["datasets"] if row["id"] == GUIDE)
    row["languages"] = [ZH, "zh-Hant"]
    pages["/v1/datasets"] = _json(data)
    with pytest.raises(PublicPageError, match="guide_identity"):
        _check(pages, active)


@pytest.mark.parametrize("base", ["http://example.org", "https://user@example.org", "https://example.org/?id=1"])
def test_bad_advertised_base_is_rejected_before_requests(base):
    read = MagicMock(side_effect=AssertionError("unexpected request"))
    with pytest.raises(PublicPageError, match="public_base_url"):
        check_public_pages(read, {}, public_base_url=base)
    read.assert_not_called()


def test_bilingual_pairs_in_numbered_shards():
    pages, spec = _site()
    pages["/sitemap.xml"] = pages["/sitemap.xml"].replace(
        f"<sitemap><loc>{BASE}/sitemap-eldenring.xml</loc></sitemap>".encode(),
        "".join(f"<sitemap><loc>{BASE}/sitemap-eldenring.{n}.xml</loc></sitemap>" for n in (1, 2)).encode(),
    )
    ui = f"<url><loc>{BASE}/ui/</loc></url>"
    first, second = "/sitemap-eldenring.1.xml", "/sitemap-eldenring.2.xml"
    pages[first] = f'<urlset {NS}>{ui}{_pair("/entries/")}</urlset>'.encode()
    pages[second] = f'<urlset {NS}>{_pair("/entries/er%3Aweapon%3Aeldenring-1")}</urlset>'.encode()
    assert _check(pages, spec)["sitemap_shards"] == 5
    pages["/sitemap.xml"] = pages["/sitemap.xml"].replace(b".2.xml", b".3.xml")
    with pytest.raises(PublicPageError, match="shard_sequence"):
        _check(pages, spec)


def test_cli_does_not_send_requests_to_advertised_site_or_follow_redirects(monkeypatch, capsys):
    script = Path(__file__).resolve().parents[3] / "scripts/check_public_pages.py"
    spec = importlib.util.spec_from_file_location("check_public_pages", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    client = MagicMock()
    client.getresponse.return_value.__enter__.return_value.status = 302
    calls = []

    def connect(host, port, **kwargs):
        calls.append((host, port))
        return client

    monkeypatch.setattr(module.http.client, "HTTPConnection", connect)
    assert module.main(["--port", "8500", "--public-base-url", BASE]) == 1
    assert calls == [("127.0.0.1", 8500)]
    client.request.assert_called_once()
    assert client.request.call_args.args[:2] == ("GET", "/v1/datasets")
    assert "http_302" in capsys.readouterr().err
