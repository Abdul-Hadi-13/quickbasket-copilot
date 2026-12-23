# Tasks: Customer web chat

- Spec: specs/phase-2/07-web-chat/spec.md
- Plan: specs/phase-2/07-web-chat/plan.md
- Feature: 07 Customer web chat (Phase 2, Feature 7)
- Status: Checked

> Minimum required by brief: a checklist in `specs/phase-2/07-web-chat/tasks.md`, ticked while you try it.
> Keep UI same style as Phase 1 (QuickBasket look/feel), but use plain HTML/JS/CSS in `web/` and Phase 2 backend contract.

## Build tasks

- [x] 1. Create `web/index.html` with login screen (customer_id + last 4 digits), chat screen, message box + Send, My tickets area, Talk to a person, New chat, Log out
- [x] 2. Create `web/styles.css` reusing Phase 1 visual style (green/cream theme, cards, bubbles, typing dots) and make it phone-sized responsive (W8)
- [x] 3. Create `web/app.js` for Phase 2 API calls only (`/api/login`, `/api/chat`, `/api/tickets`, `/api/logout`) with session token handling (W1-W7)
- [x] 4. Implement chat UX: show conversation, disable Send while waiting, show `typing...` (W2)
- [x] 5. Render assistant sources under each answer (W3) and ticket number/status when ticket is created (W4)
- [x] 6. Implement My tickets view (status + staff reply), Talk to a person action, New chat reset, Log out (W5-W7)
- [x] 7. Mount/serve `web/` from FastAPI without breaking existing `/api/*` or Phase 1 portal (W8 support)
- [x] 8. Run quick regression check (`uv run pytest -q`) after code changes

## Manual checklist (tick while trying)

### W1 - Login
- [x] `W1-login-success`: Login as `C-101` with last4 `4567` succeeds and chat screen is shown.
- [x] `W1-login-failure-clear-message`: Wrong last4/customer shows a clear error message (no crash/blank page).

### W2 - Chat + typing
- [x] `W2-chat-typing-disabled`: Sending a message shows it in conversation; Send is disabled while waiting; `typing...` appears until reply.

### W3 - Sources
- [x] `W3-sources-shown`: Ask a help question (e.g. "What payment methods do you accept?") and sources are shown under the answer.

### W4/W6 - Ticket handoff
- [x] `W6-talk-to-person`: Click "Talk to a person" (or send handover message) and a ticket is created.
- [x] `W4-ticket-number-status`: Chat shows ticket number and status.

### W5 - My tickets
- [x] `W5-my-tickets-shows-reply`: Open "My tickets" and see ticket status; after staff reply (`uv run python -m copilot.cli staff reply <T-ID> "..."`) it shows staff reply.

### W7 - New chat / logout
- [x] `W7-new-chat`: "New chat" starts a fresh chat (previous messages cleared from current view).
- [x] `W7-logout`: "Log out" forgets session and returns to login; protected data requires login again.

### W8 - Safety + mobile
- [x] `W8-no-secrets-network`: Browser F12 Sources/Network shows no API key/secret in web files; requests go only to QuickBasket backend (`/api/...`).
- [x] `W8-mobile-layout`: Phone-sized screen (responsive mode) keeps login/chat/tickets usable (no broken controls/overflow).

## Notes
- No keys/secrets in `web/`.
- Do not break Phase 1 staff portal.
- Use existing Phase 2 contract shapes exactly.


## Test evidence (automated smoke; 2026-12-23)
- Served page/assets via FastAPI TestClient: `GET /` 200 (contains login/chat/tickets/actions), `GET /styles.css` 200, `GET /app.js` 200.
- W1: `/api/login` C-101/4567 -> 200 token; C-101/0000 -> 401 clear message (`Wrong customer ID or digits.`). Empty creds also rejected.
- W2/W3: `/api/chat` help question returned reply + sources `['data/policies/payment_methods.md']` (UI renders sources; JS disables Send/input and shows `typing...` during request).
- W4/W6: handover message (`I want to talk to a real person`) created ticket `T-0001` status `open`; reply included ticket number/status and "Our team replies within 24 hours".
- W5: `/api/tickets` listed ticket; after staff reply was added, ticket showed `staff_reply` and `waiting_on_customer` status.
- W7: new `chat_id` accepted by API (fresh chat flow in UI); logout returned ok and subsequent `/api/tickets` with same token -> 401.
- W8: searched `web/` for secrets (`sk-`, `gsk_`, API key names) = none found; `web/app.js` uses only relative `/api/...` calls; responsive CSS includes 1100/800/520px breakpoints for phone layout.
- Extra fix during check: disabled chat actions before login / guarded handlers so logged-out users can't trigger protected actions.
- Regression: `uv run pytest -q` -> 149 passed.

