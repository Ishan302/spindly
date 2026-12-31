"""Tests for .claude/specs/analytics-coming-soon.md."""

import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import pytest

import database.db as db

EMAIL = "demo@spendly.com"
PASSWORD = "demo123"

VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "source", "track", "wbr",
}


class Page(HTMLParser):
    """Collects elements (tag, attributes, text) and the visible text."""

    def __init__(self, html):
        super().__init__()
        self.elements = []
        self._open = []
        self._text = []
        self.feed(html)
        self.close()
        self.text = " ".join(" ".join(self._text).split())

    def handle_starttag(self, tag, attrs):
        element = {"tag": tag, "attrs": dict(attrs), "text": []}
        self.elements.append(element)
        if tag not in VOID_TAGS:
            self._open.append(element)

    def handle_endtag(self, tag):
        for index in range(len(self._open) - 1, -1, -1):
            if self._open[index]["tag"] == tag:
                del self._open[index:]
                return

    def handle_data(self, data):
        if any(e["tag"] in ("script", "style") for e in self._open):
            return
        self._text.append(data)
        for element in self._open:
            element["text"].append(data)

    def find(self, *tags):
        return [e for e in self.elements if e["tag"] in tags]

    def links_labelled(self, label):
        return [a for a in self.find("a") if text_of(a) == label]


def text_of(element):
    return " ".join("".join(element["text"]).split())


def get_page(client, path):
    response = client.get(path)
    assert response.status_code == 200, path
    return Page(response.get_data(as_text=True))


def image_urls(client):
    """Every image URL used by /analytics, in its markup and stylesheets."""
    page = get_page(client, "/analytics")
    urls = []
    for element in page.find("img", "source"):
        attrs = element["attrs"]
        if "src" in attrs:
            urls.append(attrs["src"])
        for candidate in (attrs.get("srcset") or "").split(","):
            if candidate.strip():
                urls.append(candidate.split()[0])

    for link in page.find("link"):
        href = link["attrs"].get("href", "")
        if link["attrs"].get("rel") != "stylesheet" or urlsplit(href).netloc:
            continue
        response = client.get(href)
        assert response.status_code == 200, href
        css = response.get_data(as_text=True)
        css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
        for url in re.findall(r"url\(\s*['\"]?([^'\")]+)['\"]?\s*\)", css):
            if not url.startswith(("data:", "#")):
                urls.append(urljoin(href, url))
    return urls


@pytest.fixture
def user_id(app):
    return db.create_user("Demo User", EMAIL, PASSWORD)


@pytest.fixture
def logged_in(client, user_id):
    response = client.post("/login", data={"email": EMAIL, "password": PASSWORD})
    assert response.status_code == 302
    return client


class TestAccess:
    def test_analytics_when_logged_out_redirects_to_login(self, client):
        response = client.get("/analytics")

        assert response.status_code == 302
        assert urlsplit(response.headers["Location"]).path == "/login"

    def test_analytics_when_logged_in_returns_200(self, logged_in):
        assert logged_in.get("/analytics").status_code == 200

    def test_analytics_with_unknown_user_session_redirects_and_clears(self, client):
        with client.session_transaction() as session:
            session["user_id"] = 999999
            session["user_name"] = "Ghost"

        response = client.get("/analytics")

        assert response.status_code == 302
        assert urlsplit(response.headers["Location"]).path == "/login"
        with client.session_transaction() as session:
            assert dict(session) == {}

    def test_analytics_after_user_deleted_redirects_and_clears(
        self, logged_in, user_id
    ):
        conn = db.get_db()
        try:
            with conn:
                conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        finally:
            conn.close()

        response = logged_in.get("/analytics")

        assert response.status_code == 302
        assert urlsplit(response.headers["Location"]).path == "/login"
        with logged_in.session_transaction() as session:
            assert "user_id" not in session

    def test_analytics_after_logout_redirects_to_login(self, logged_in):
        logged_in.get("/logout")

        response = logged_in.get("/analytics")

        assert response.status_code == 302
        assert urlsplit(response.headers["Location"]).path == "/login"

    @pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
    def test_analytics_with_non_get_method_returns_405(self, logged_in, method):
        response = getattr(logged_in, method)("/analytics")

        assert response.status_code == 405


class TestNavbar:
    @pytest.mark.parametrize("path", ["/", "/terms", "/privacy", "/profile",
                                      "/analytics"])
    def test_navbar_when_logged_in_shows_analytics_link(self, logged_in, path):
        links = get_page(logged_in, path).links_labelled("Analytics")

        assert len(links) == 1
        assert links[0]["attrs"]["href"] == "/analytics"

    @pytest.mark.parametrize("path", ["/", "/terms", "/privacy", "/login",
                                      "/register"])
    def test_navbar_when_logged_out_hides_analytics_link(self, client, path):
        page = get_page(client, path)

        assert page.links_labelled("Analytics") == []
        assert [a for a in page.find("a")
                if a["attrs"].get("href") == "/analytics"] == []

    def test_navbar_link_on_analytics_is_marked_current(self, logged_in):
        link = get_page(logged_in, "/analytics").links_labelled("Analytics")[0]

        assert "active" in link["attrs"].get("class", "").split()
        assert link["attrs"].get("aria-current") == "page"

    @pytest.mark.parametrize("path", ["/", "/terms", "/privacy", "/profile"])
    def test_navbar_link_elsewhere_is_not_marked_current(self, logged_in, path):
        link = get_page(logged_in, path).links_labelled("Analytics")[0]

        assert "active" not in link["attrs"].get("class", "").split()
        assert "aria-current" not in link["attrs"]


class TestContent:
    @pytest.mark.parametrize("text", [
        "Coming soon",
        "Advanced Analytics is on the way",
        "Sample data",
    ])
    def test_analytics_page_shows_required_text(self, logged_in, text):
        assert text in get_page(logged_in, "/analytics").text

    @pytest.mark.parametrize("title", [
        "Spending trends", "Category insights", "Smart summaries",
    ])
    def test_analytics_page_shows_feature_card(self, logged_in, title):
        headings = get_page(logged_in, "/analytics").find("h2", "h3", "h4")

        assert [text_of(h) for h in headings].count(title) == 1

    def test_back_link_points_to_profile(self, logged_in):
        links = get_page(logged_in, "/analytics").links_labelled(
            "Back to my profile"
        )

        assert len(links) == 1
        assert links[0]["attrs"]["href"] == "/profile"
        assert logged_in.get(links[0]["attrs"]["href"]).status_code == 200

    def test_analytics_page_uses_base_layout_and_own_stylesheet(self, logged_in):
        hrefs = [
            link["attrs"].get("href", "")
            for link in get_page(logged_in, "/analytics").find("link")
        ]

        assert "/static/css/style.css" in hrefs
        assert "/static/css/analytics.css" in hrefs
        assert logged_in.get("/static/css/analytics.css").status_code == 200

    def test_analytics_page_images_are_all_served(self, logged_in):
        urls = image_urls(logged_in)

        assert urls, "expected the page to reference images"
        broken = []
        for url in sorted(set(urls)):
            response = logged_in.get(url)
            if response.status_code != 200 or not response.mimetype.startswith(
                "image/"
            ):
                broken.append((url, response.status_code, response.mimetype))
        assert broken == []

    def test_analytics_page_has_no_inline_styles_or_scripts(self, logged_in):
        page = get_page(logged_in, "/analytics")

        assert page.find("style") == []
        assert [e["tag"] for e in page.elements if "style" in e["attrs"]] == []
        assert [s for s in page.find("script") if "src" not in s["attrs"]] == []
        assert [
            name for e in page.elements for name in e["attrs"]
            if name.startswith("on")
        ] == []

    def test_analytics_page_shows_amounts_in_rupees(self, logged_in):
        text = get_page(logged_in, "/analytics").text

        assert re.search(r"₹\s?\d", text)
        assert "$" not in text
        assert "USD" not in text


class TestSampleData:
    def test_analytics_figures_ignore_user_expenses(
        self, logged_in, user_id, add_expense
    ):
        before = get_page(logged_in, "/analytics").text

        add_expense(user_id, 987654.32, "Bills", "2026-12-01", "Private rent")
        after = get_page(logged_in, "/analytics").text

        assert after == before
        assert "Private rent" not in after

    def test_analytics_visit_does_not_change_database(
        self, logged_in, user_id, add_expense
    ):
        add_expense(user_id, 500.00, "Food", "2026-12-01", "Lunch")

        def dump():
            conn = db.get_db()
            try:
                return list(conn.iterdump())
            finally:
                conn.close()

        before = dump()
        assert logged_in.get("/analytics").status_code == 200

        assert dump() == before
