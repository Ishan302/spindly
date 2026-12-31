# Spec: Add Expense

## Overview
Step 7 replaces the `/expenses/add` stub with a working form so a logged-in user
can record an expense (amount, category, date, optional description). It is the
first step that lets users put their own data into Spendly; until now the
profile page could only show seeded rows. The saved expense appears immediately
in the profile page's stats, transaction list and category breakdown.

## Depends on
- Step 1: Database setup (`expenses` table, `CATEGORIES`)
- Step 3: Login / Logout (`session["user_id"]`)
- Step 4: Profile page UI
- Step 5: Backend routes for profile
- Step 6: Date filter (stored dates must stay ISO `YYYY-MM-DD`)

## Routes
- `GET /expenses/add` — show the empty form, date pre-filled with today — logged-in
- `POST /expenses/add` — validate, save and redirect to `/profile` — logged-in

Both replace the existing stub. Unauthenticated requests redirect to `/login`.
A session for a user that no longer exists is cleared and redirected to
`/login`, and nothing is saved.

Validation (on failure: re-render the form with status 200, an error message and
the submitted values kept):

| Field | Rule |
|---|---|
| `amount` | Required, a finite number greater than 0 and at most 10,000,000, at most 2 decimal places |
| `category` | Required, exactly one of `CATEGORIES` |
| `date` | Required, a real date in `YYYY-MM-DD`, not later than today |
| `description` | Optional, trimmed, at most 200 characters |

The expense owner is always `session["user_id"]`; a `user_id` sent in the form
is ignored.

## Database changes
No database changes. The `expenses` table in `database/db.py` already has every
column needed. A new helper is added:
`create_expense(user_id, amount, category, expense_date, description)`, which
inserts one row and returns its id.

## Templates
- **Create:** `templates/add_expense.html` — extends `base.html`; a `method="post"`
  form with `action="{{ url_for('add_expense') }}"`, a number input
  (`step="0.01"`) labelled "Amount (₹)", a category `<select>` built from
  `CATEGORIES`, a date input (`max` set to today), a description input
  (`maxlength="200"`), a submit button and a "Cancel" link to `url_for('profile')`
- **Modify:** `templates/profile.html` — add an "Add expense" link to
  `url_for('add_expense')`

## Files to change
- `app.py` — implement `add_expense` for GET and POST
- `database/db.py` — add `create_expense`
- `templates/profile.html` — "Add expense" link
- `static/css/profile.css` — style for that link
- `CLAUDE.md` — mark `/expenses/add` as implemented and list `create_expense`

## Files to create
- `templates/add_expense.html`
- `static/css/add_expense.css`
- `tests/test_add_expense.py`

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs — raw `sqlite3` only via `get_db()`
- Parameterised queries only
- Passwords hashed with werkzeug (unchanged; no auth changes in this step)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- DB logic stays in `database/db.py`; validation stays in `app.py`
- Redirect after a successful POST so a refresh does not save twice
- Use `url_for()` for every internal link
- Currency is ₹ only
- Reuse the existing form classes (`form-group`, `form-input`, `btn-submit`,
  `auth-error`); no inline styles or scripts
- Python 3.9 compatible
- Do not implement the edit or delete stubs (Steps 8 and 9)
- CSRF protection is out of scope: no form in the app has it yet

## Definition of done
- [ ] Logged out, `GET` and `POST /expenses/add` redirect to `/login` and save nothing
- [ ] Logged in, `/expenses/add` shows the form with today's date and all 7 categories
- [ ] The profile page has an "Add expense" link that opens the form
- [ ] A valid submission redirects to `/profile`, where the expense is listed (if among the 10 newest) and totals and breakdown include it
- [ ] An expense with a blank description saves successfully
- [ ] Amounts that are blank, non-numeric, zero, negative, `nan`, `inf`, above the limit or with 3 decimal places show an error and save nothing
- [ ] A category outside the list shows an error and saves nothing
- [ ] A blank, malformed, impossible (`2026-02-30`) or future date shows an error and saves nothing
- [ ] A description over 200 characters shows an error and saves nothing
- [ ] After an error the entered values are still in the form
- [ ] A description such as `'); DROP TABLE expenses;--` is stored and shown as plain text
- [ ] The form is usable at mobile width
