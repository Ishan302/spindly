# Spec: Analytics Coming Soon

## Overview
A login-protected `/analytics` page announcing that Advanced Analytics is coming soon.
Design: https://www.figma.com/design/SSRrCxUsRuwlFNKIFaMxVD (desktop and mobile frames).

## Depends on
03-login-logout, 04-profile-page

## Routes
- `GET /analytics` — logged in only

## Database changes
None.

## Templates
- Create `templates/analytics.html`, extending `base.html`
- Modify `templates/base.html`: add the "Analytics" navbar link

## Files to change
`app.py`, `templates/base.html`, `static/css/style.css`

## Files to create
`templates/analytics.html`, `static/css/analytics.css`, `static/img/analytics/*.svg`

## New dependencies
None.

## Rules for implementation
- Use the existing `session["user_id"]` check, as `/profile` does
- No inline styles or scripts
- All preview figures are static sample data, in ₹

## Definition of done
- A logged-out request to `/analytics` redirects to `/login`
- A session for a user that no longer exists is cleared and redirected to `/login`
- A logged-in request returns 200
- The navbar shows "Analytics" only to logged-in users
- The link has the `active` class and `aria-current="page"` on `/analytics` only
- The page shows "Coming soon", "Advanced Analytics is on the way", a preview labelled
  "Sample data" and three cards: Spending trends, Category insights, Smart summaries
- "Back to my profile" links to `/profile`
- Every image referenced by the page is served successfully
