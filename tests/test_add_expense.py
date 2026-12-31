"""Tests for Step 7: Add Expense (spec: .claude/specs/07-add-expense.md)."""

import os
import re
from datetime import date, timedelta
from html.parser import HTMLParser

import pytest

import database.db as db

URL = "/expenses/add"
EMAIL = "demo@spendly.com"
PASSWORD = "demo123"
CATEGORIES = ["Food", "Transport", "Bills", "Health", "Entertainment", "Shopping", "Other"]
INJECTION = "'); DROP TABLE expenses;--"


class PageParser(HTMLParser):
    """Collects the form controls, links, labels and error text of a page."""

    def __init__(self):
        super().__init__()
        self.forms = []
        self.inputs = {}
        self.options = []
        self.links = []
        self.labels = []
        self.error = ""
        self.submit_buttons = 0
        self._capture = None
        self._error_tag = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            self.forms.append(attrs)
        elif tag in ("input", "select", "textarea") and attrs.get("name"):
            self.inputs[attrs["name"]] = dict(attrs, tag=tag)
        if tag == "option":
            self.options.append(dict(attrs, text=""))
            self._capture = "option"
        elif tag == "a":
            self.links.append({"href": attrs.get("href"), "text": ""})
            self._capture = "a"
        elif tag == "label":
            self.labels.append("")
            self._capture = "label"
        if tag == "button" and attrs.get("type", "submit") == "submit":
            self.submit_buttons += 1
        if tag == "input" and attrs.get("type") == "submit":
            self.submit_buttons += 1
        if "auth-error" in (attrs.get("class") or "").split():
            self._error_tag = tag

    def handle_endtag(self, tag):
        if tag == self._capture:
            self._capture = None
        if tag == self._error_tag:
            self._error_tag = None

    def handle_data(self, data):
        if self._error_tag:
            self.error += data.strip()
        if self._capture == "option":
            self.options[-1]["text"] += data.strip()
        elif self._capture == "a":
            self.links[-1]["text"] += data.strip()
        elif self._capture == "label":
            self.labels[-1] += data.strip()


def parse(response):
    parser = PageParser()
    parser.feed(response.get_data(as_text=True))
    return parser


def option_value(option):
    return option.get("value", option["text"])


def today_iso():
    return date.today().isoformat()


def days_from_today(days):
    return (date.today() + timedelta(days=days)).isoformat()


def valid_form(**overrides):
    data = {
        "amount": "250.50",
        "category": "Food",
        "date": today_iso(),
        "description": "Lunch with team",
    }
    data.update(overrides)
    return data


def expense_rows():
    conn = db.get_db()
    try:
        return conn.execute("SELECT * FROM expenses ORDER BY id").fetchall()
    finally:
        conn.close()


def stat_value(html, label):
    pattern = (
        r'profile-stat-label">\s*' + re.escape(label)
        + r'\s*</span>\s*<span class="profile-stat-value">\s*(.*?)\s*</span>'
    )
    return re.search(pattern, html, re.S).group(1)


def assert_redirects_to(response, path):
    assert response.status_code == 302
    assert response.headers["Location"].endswith(path)


def assert_rejected(response):
    assert response.status_code == 200
    assert parse(response).error, "expected an error message in .auth-error"
    assert expense_rows() == []


@pytest.fixture
def user_id(app):
    return db.create_user("Demo User", EMAIL, PASSWORD)


@pytest.fixture
def logged_in(client, user_id):
    client.post("/login", data={"email": EMAIL, "password": PASSWORD})
    return client


class TestAuth:
    def test_get_logged_out_redirects_to_login(self, client):
        assert_redirects_to(client.get(URL), "/login")

    def test_post_logged_out_redirects_and_saves_nothing(self, client, user_id):
        response = client.post(URL, data=valid_form(user_id=str(user_id)))

        assert_redirects_to(response, "/login")
        assert expense_rows() == []

    @pytest.mark.parametrize("method", ["get", "post"])
    def test_stale_session_is_cleared_and_redirected(self, client, method):
        with client.session_transaction() as session:
            session["user_id"] = 9999

        if method == "get":
            response = client.get(URL)
        else:
            response = client.post(URL, data=valid_form())

        assert_redirects_to(response, "/login")
        assert expense_rows() == []
        with client.session_transaction() as session:
            assert "user_id" not in session

    @pytest.mark.parametrize("method", ["put", "patch", "delete"])
    def test_unsupported_method_returns_405(self, logged_in, method):
        response = getattr(logged_in, method)(URL)

        assert response.status_code == 405


class TestFormPage:
    def test_get_posts_to_add_expense(self, logged_in):
        response = logged_in.get(URL)
        forms = parse(response).forms

        assert response.status_code == 200
        assert any(
            f.get("method", "").lower() == "post" and f.get("action") == URL
            for f in forms
        ), forms

    def test_amount_is_number_input_with_rupee_label(self, logged_in):
        page = parse(logged_in.get(URL))

        assert page.inputs["amount"].get("type") == "number"
        assert page.inputs["amount"].get("step") == "0.01"
        assert "Amount (₹)" in page.labels

    def test_category_select_lists_exactly_the_seven_categories(self, logged_in):
        page = parse(logged_in.get(URL))
        offered = [option_value(o) for o in page.options if option_value(o)]

        assert page.inputs["category"]["tag"] == "select"
        assert offered == CATEGORIES

    def test_date_is_prefilled_with_and_capped_at_today(self, logged_in):
        field = parse(logged_in.get(URL)).inputs["date"]

        assert field.get("type") == "date"
        assert field.get("value") == today_iso()
        assert field.get("max") == today_iso()

    def test_form_is_otherwise_empty(self, logged_in):
        page = parse(logged_in.get(URL))

        assert not page.inputs["amount"].get("value")
        assert not page.inputs["description"].get("value")
        assert page.error == ""

    def test_description_has_maxlength_200(self, logged_in):
        page = parse(logged_in.get(URL))

        assert page.inputs["description"].get("maxlength") == "200"

    def test_has_submit_button_and_cancel_link_to_profile(self, logged_in):
        page = parse(logged_in.get(URL))

        assert page.submit_buttons >= 1
        assert {"href": "/profile", "text": "Cancel"} in page.links

    def test_uses_shared_layout_and_form_classes_without_inline_code(self, logged_in):
        html = logged_in.get(URL).get_data(as_text=True)

        assert "css/style.css" in html
        for css_class in ("form-group", "form-input", "btn-submit"):
            assert css_class in html
        assert "<style" not in html
        assert not re.search(r"\sstyle=", html)
        assert not re.search(r"<script(?![^>]*\ssrc=)", html)
        assert "$" not in html

    def test_stylesheet_uses_variables_instead_of_hex_colours(self, app):
        path = os.path.join(app.static_folder, "css", "add_expense.css")
        with open(path, encoding="utf-8") as stylesheet:
            css = stylesheet.read()

        assert not re.findall(r":[^;{}]*#[0-9a-fA-F]{3,8}\b", css)


class TestProfileLink:
    def test_profile_has_add_expense_link(self, logged_in):
        page = parse(logged_in.get("/profile"))

        assert any(
            link["href"] == URL and "Add expense" in link["text"]
            for link in page.links
        ), page.links


class TestSave:
    def test_valid_post_redirects_to_profile_and_saves_row(self, logged_in, user_id):
        response = logged_in.post(URL, data=valid_form(date=days_from_today(-3)))

        assert_redirects_to(response, "/profile")
        rows = expense_rows()
        assert len(rows) == 1
        assert rows[0]["user_id"] == user_id
        assert rows[0]["amount"] == pytest.approx(250.50)
        assert rows[0]["category"] == "Food"
        assert rows[0]["date"] == days_from_today(-3)
        assert rows[0]["description"] == "Lunch with team"

    def test_refresh_after_redirect_does_not_save_twice(self, logged_in):
        response = logged_in.post(URL, data=valid_form(), follow_redirects=True)
        logged_in.get("/profile")

        assert response.status_code == 200
        assert response.request.path == "/profile"
        assert len(expense_rows()) == 1

    def test_form_user_id_is_ignored(self, logged_in, user_id):
        other = db.create_user("Other User", "other@spendly.com", "other123")

        logged_in.post(URL, data=valid_form(user_id=str(other)))

        assert [r["user_id"] for r in expense_rows()] == [user_id]

    @pytest.mark.parametrize("category", CATEGORIES)
    def test_each_category_is_accepted(self, logged_in, category):
        response = logged_in.post(URL, data=valid_form(category=category))

        assert_redirects_to(response, "/profile")
        assert [r["category"] for r in expense_rows()] == [category]

    @pytest.mark.parametrize(
        "amount", ["0.01", "1", "99.9", "9999999.99", "10000000", "10000000.00"]
    )
    def test_boundary_amount_is_accepted(self, logged_in, amount):
        response = logged_in.post(URL, data=valid_form(amount=amount))

        assert_redirects_to(response, "/profile")
        assert [r["amount"] for r in expense_rows()] == [pytest.approx(float(amount))]

    @pytest.mark.parametrize("when", ["2000-01-01", "2024-02-29"])
    def test_past_date_is_accepted(self, logged_in, when):
        response = logged_in.post(URL, data=valid_form(date=when))

        assert_redirects_to(response, "/profile")
        assert [r["date"] for r in expense_rows()] == [when]

    @pytest.mark.parametrize("description", ["", "     "])
    def test_blank_description_saves(self, logged_in, description):
        response = logged_in.post(URL, data=valid_form(description=description))

        assert_redirects_to(response, "/profile")
        rows = expense_rows()
        assert len(rows) == 1
        assert not rows[0]["description"]

    def test_omitted_description_saves(self, logged_in):
        data = valid_form()
        del data["description"]

        response = logged_in.post(URL, data=data)

        assert_redirects_to(response, "/profile")
        assert len(expense_rows()) == 1

    def test_description_is_trimmed(self, logged_in):
        logged_in.post(URL, data=valid_form(description="   Chai   "))

        assert [r["description"] for r in expense_rows()] == ["Chai"]

    def test_description_of_200_characters_is_accepted(self, logged_in):
        logged_in.post(URL, data=valid_form(description="x" * 200))

        assert [r["description"] for r in expense_rows()] == ["x" * 200]

    def test_description_length_is_checked_after_trimming(self, logged_in):
        padded = "  " + "x" * 200 + "  "

        response = logged_in.post(URL, data=valid_form(description=padded))

        assert_redirects_to(response, "/profile")
        assert [r["description"] for r in expense_rows()] == ["x" * 200]

    def test_sql_injection_description_is_stored_and_shown_as_text(self, logged_in):
        response = logged_in.post(
            URL, data=valid_form(description=INJECTION), follow_redirects=True
        )

        assert [r["description"] for r in expense_rows()] == [INJECTION]
        assert "&#39;); DROP TABLE expenses;--" in response.get_data(as_text=True)

    def test_html_in_description_is_escaped_on_profile(self, logged_in):
        response = logged_in.post(
            URL,
            data=valid_form(description="<script>alert(1)</script>"),
            follow_redirects=True,
        )
        html = response.get_data(as_text=True)

        assert "<script>alert(1)</script>" not in html
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


class TestProfileReflectsExpense:
    def test_listed_and_counted_in_totals_and_breakdown(
        self, logged_in, user_id, add_expense
    ):
        add_expense(user_id, 100.00, "Food", days_from_today(-1), "Old snack")

        response = logged_in.post(
            URL,
            data=valid_form(
                amount="1250.25", category="Shopping", description="New shoes"
            ),
            follow_redirects=True,
        )
        html = response.get_data(as_text=True)

        assert "New shoes" in html
        assert "₹1,250.25" in html
        assert "₹1,350.25" in stat_value(html, "Total spent")
        assert stat_value(html, "Transactions") == "2"
        assert stat_value(html, "Top category") == "Shopping"
        assert "profile-bar--shopping" in html

    def test_older_than_10_newest_is_counted_but_not_listed(
        self, logged_in, user_id, add_expense
    ):
        for i in range(10):
            add_expense(user_id, 10.00, "Food", today_iso(), "Recent %d" % i)

        response = logged_in.post(
            URL,
            data=valid_form(
                amount="500",
                category="Bills",
                date="2000-01-01",
                description="Ancient bill",
            ),
            follow_redirects=True,
        )
        html = response.get_data(as_text=True)

        assert "Ancient bill" not in html
        assert "₹600.00" in stat_value(html, "Total spent")
        assert stat_value(html, "Transactions") == "11"
        assert "profile-bar--bills" in html

    def test_other_user_does_not_see_the_expense(self, app, logged_in):
        db.create_user("Other User", "other@spendly.com", "other123")
        logged_in.post(URL, data=valid_form(description="PrivateRent"))
        other = app.test_client()
        other.post(
            "/login", data={"email": "other@spendly.com", "password": "other123"}
        )

        response = other.get("/profile")

        assert response.status_code == 200
        assert "PrivateRent" not in response.get_data(as_text=True)


class TestValidation:
    @pytest.mark.parametrize(
        "amount",
        [
            "", "   ", "abc", "12abc", "1,000", "₹100",
            "0", "0.00", "-1", "-0.01",
            "nan", "NaN", "inf", "-inf", "Infinity", "1e309",
            "10000000.01", "10000001",
            "1.234", "0.001",
        ],
    )
    def test_invalid_amount_is_rejected(self, logged_in, amount):
        assert_rejected(logged_in.post(URL, data=valid_form(amount=amount)))

    @pytest.mark.parametrize(
        "category",
        ["", "Travel", "food", "FOOD", "Food,Bills", "' OR '1'='1"],
    )
    def test_invalid_category_is_rejected(self, logged_in, category):
        assert_rejected(logged_in.post(URL, data=valid_form(category=category)))

    @pytest.mark.parametrize(
        "when",
        [
            "", "yesterday", "05-01-2026", "2026/01/05", "20260105",
            "2026-1-5", "2026-01-05T10:00", "2026-02-30", "2025-02-29",
            "2026-13-01",
        ],
    )
    def test_malformed_or_impossible_date_is_rejected(self, logged_in, when):
        assert_rejected(logged_in.post(URL, data=valid_form(date=when)))

    @pytest.mark.parametrize("days", [1, 365])
    def test_future_date_is_rejected(self, logged_in, days):
        data = valid_form(date=days_from_today(days))

        assert_rejected(logged_in.post(URL, data=data))

    @pytest.mark.parametrize("length", [201, 5000])
    def test_too_long_description_is_rejected(self, logged_in, length):
        data = valid_form(description="x" * length)

        assert_rejected(logged_in.post(URL, data=data))

    @pytest.mark.parametrize("field", ["amount", "category", "date"])
    def test_missing_required_field_is_rejected(self, logged_in, field):
        data = valid_form()
        del data[field]

        assert_rejected(logged_in.post(URL, data=data))


class TestValuesKeptAfterError:
    @pytest.mark.parametrize(
        "bad_field, bad_value",
        [
            ("amount", "-5"),
            ("date", "2026-02-30"),
            ("description", "y" * 201),
        ],
    )
    def test_submitted_values_are_kept(self, logged_in, bad_field, bad_value):
        data = valid_form(category="Health", date=days_from_today(-2))
        data[bad_field] = bad_value

        response = logged_in.post(URL, data=data)
        page = parse(response)

        assert_rejected(response)
        for name in ("amount", "date", "description"):
            assert page.inputs[name].get("value") == data[name], name
        selected = [option_value(o) for o in page.options if "selected" in o]
        assert selected == ["Health"]

    def test_values_are_kept_when_category_is_invalid(self, logged_in):
        data = valid_form(category="Travel", date=days_from_today(-2))

        response = logged_in.post(URL, data=data)
        page = parse(response)

        assert_rejected(response)
        for name in ("amount", "date", "description"):
            assert page.inputs[name].get("value") == data[name], name

    def test_kept_description_with_quotes_is_escaped(self, logged_in):
        description = '"><script>alert(1)</script>'

        response = logged_in.post(
            URL, data=valid_form(amount="0", description=description)
        )

        assert_rejected(response)
        assert parse(response).inputs["description"].get("value") == description
        assert "<script>alert(1)</script>" not in response.get_data(as_text=True)


class TestCreateExpenseHelper:
    def test_inserts_one_row_and_returns_its_id(self, user_id):
        new_id = db.create_expense(user_id, 42.50, "Other", "2026-01-15", "Stamps")

        rows = expense_rows()
        assert len(rows) == 1
        assert rows[0]["id"] == new_id
        assert (
            rows[0]["user_id"],
            rows[0]["amount"],
            rows[0]["category"],
            rows[0]["date"],
            rows[0]["description"],
        ) == (user_id, 42.50, "Other", "2026-01-15", "Stamps")


def test_amount_without_leading_zero_is_accepted(app):
    import app as app_module

    assert app_module.validate_expense(".5", "Food", "2026-01-01", "") is None
