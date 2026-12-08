# Every page must carry the same main menu, and every menu link must lead somewhere.
import re
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PAGES = {
    "/index.html": "index.html",
    "/network.html": "network.html",
    "/approval.html": "approval.html",
    "/mikrotik": "mikrotik.html",
}


class Menu(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        found = dict(attrs)
        if found.get("id"):
            self.ids.add(found["id"])
        if tag == "a" and "nav-link" in (found.get("class") or "").split():
            self.links.append((found.get("href"), "aria-current" in found))


def read(filename):
    parser = Menu()
    parser.feed((ROOT / filename).read_text(encoding="utf-8"))
    return parser


def test_every_page_has_the_same_menu():
    menus = {name: [href for href, _cur in read(name).links] for name in PAGES.values()}
    first = menus["index.html"]
    assert len(first) >= 4
    for name, hrefs in menus.items():
        assert hrefs == first, name + " menu differs from index.html"


def test_each_page_marks_itself_current():
    for route, name in PAGES.items():
        current = [href for href, cur in read(name).links if cur]
        assert current == [route], name


def test_every_menu_link_leads_somewhere():
    main_py = (ROOT / "backend" / "app" / "main.py").read_text(encoding="utf-8")
    routes = set(re.findall("@app[.]get[(].(/[A-Za-z0-9_./-]*).[)]", main_py))
    for name in PAGES.values():
        for href, _cur in read(name).links:
            assert href and href.startswith("/"), name + " has a dead menu link: " + str(href)
            path, _sep, fragment = href.partition("#")
            assert path in routes, name + " links to " + path + " which main.py does not serve"
            if fragment:
                assert fragment in read(PAGES[path]).ids, href + " has no matching id"


def test_no_link_goes_nowhere():
    needle = "href=" + chr(34) + "#" + chr(34)
    for name in PAGES.values():
        text = (ROOT / name).read_text(encoding="utf-8")
        assert needle not in text, name + " has a link that goes nowhere"
