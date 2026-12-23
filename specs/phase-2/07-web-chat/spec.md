# Spec: Customer web chat

- Feature: 07 Customer web chat (Phase 2, Feature 7)
- Status: Checked

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
<!-- Why do we need this feature, and who uses it? 2 or 3 lines. -->
QuickBasket customers need a simple website chat where they can log in, ask for help, and see ticket updates without staff in the chat. This feature provides the customer-facing web page that uses the existing Phase 2 backend so customers can get verified answers, sources, and support handoff on both desktop and phone screens.

## 2. User stories
<!-- As a (user), I want (action), so that (reason). -->
- As a customer, I want to log in with my customer ID and the last 4 phone digits, so that I can use my own support chat safely.
- As a customer, I want to chat with the assistant and see when it is working, so that I know my message was received.
- As a customer, I want to see sources and ticket details in the chat, so that I can trust the answer and track handoff.
- As a customer, I want to view my tickets, ask for a person, start a new chat, and log out, so that I can control my support session.

## 3. Rules
<!-- Use the numbers from CLIENT-BRIEF.md. Write each rule in your own words. -->
- W1: A login screen asks for customer ID and the last 4 phone digits. A failed login shows a clear message.
- W2: A chat screen shows the conversation, a message box, and a Send button. While the assistant is working, Send is disabled and a "typing..." note is shown.
- W3: Under each assistant answer, the sources used are shown.
- W4: When a ticket is created, the chat shows the ticket number and status.
- W5: A "My tickets" view lists the logged-in customer's tickets with status and staff reply.
- W6: A "Talk to a person" button hands the chat to the support team (human handover reason).
- W7: A "New chat" button starts a fresh chat. A "Log out" button forgets the session.
- W8: The page contains no API keys or secrets and talks only to our backend. It works on a phone-sized screen.

## 4. Acceptance criteria
<!-- At least one for every rule. Use Given / When / Then with real numbers. Each one becomes a test. -->
- W1-a: Given customer `C-101` exists with phone ending `4567`, when the user enters `C-101` and `4567` and submits login, then login succeeds and the chat screen is shown for C-101.
- W1-b: Given the login screen is shown, when the user enters `C-101` and wrong digits `0000` (or an unknown customer), then login fails and a clear error message is shown (no crash, no blank page).
- W2-a: Given C-101 is logged in, when the user types a message and clicks Send, then the message appears in the conversation, the Send action is disabled while waiting, and a "typing..." note is visible until the reply arrives.
- W3-a: Given C-101 is logged in and asks "What payment methods do you accept?", when the assistant replies, then the answer shows at least one source under the reply (for example the payment methods help source).
- W4-a: Given C-101 is logged in, when a handover/ticket is created during chat, then the chat shows the ticket number (for example `T-0001`) and its status.
- W5-a: Given C-101 has a ticket with a staff reply, when the user opens "My tickets", then the list shows that customer's tickets including status and staff reply.
- W6-a: Given C-101 is logged in, when the user clicks "Talk to a person", then the chat is handed to the support team and a ticket number/status is shown.
- W7-a: Given C-101 is logged in and has messages in the current chat, when the user clicks "New chat", then a fresh chat starts and previous messages are no longer shown in the current conversation view.
- W7-b: Given C-101 is logged in, when the user clicks "Log out", then the session is forgotten and the login screen is shown; protected actions require login again.
- W8-a: Given the web page files are loaded in a browser, when inspecting page source and browser network/assets, then no API key or secret value is present in web files and requests go only to the QuickBasket backend.
- W8-b: Given the page is opened on a phone-sized screen, when viewing login, chat, and My tickets, then content remains usable (no broken/hidden core controls; message box, Send, and ticket list are accessible).

## 5. Edge cases
<!-- Unusual inputs or situations, and what should happen. -->
- Empty message: Send does nothing (or shows a small validation hint); no empty chat request is sent.
- Backend/chat error: show a clear friendly error in the chat area; page does not crash.
- Login expired/invalid token (401): clear session and return to login with a clear message.
- No sources returned: do not show a broken sources block; show nothing or a neutral "No sources" label consistently.
- No tickets yet: "My tickets" shows a clear empty state.
- Ticket created twice for same issue: UI shows the returned ticket number/status (same ticket may be reused by backend).
- Double-click Send / rapid clicks: only one request in flight; button stays disabled until response or error.
- Staff reply is empty/null: show ticket status and leave reply area empty/neutral.
- Phone-sized layout: long replies/sources/ticket text wrap without horizontal overflow.

## 6. Not included
- Real sign-up, passwords, OTP, or profile management.
- Staff web page (bonus).
- Streaming replies in web chat (bonus).
- Online deployment (bonus).
- Changes to Phase 1 staff portal behavior.
- New backend business rules beyond what Features 5/6 already provide.

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| What should the web chat include? | Login, chat, "typing...", sources, ticket number, My tickets, Talk to a person, New chat, Log out (W1-W8). |
| Where does the page live and what stack? | Page in `web/` (plain HTML/JS served by FastAPI) or Next.js; our choice. |
| Can the page contain keys or call other services? | No keys/secrets in any web file; it calls only our backend (W8). |
| Does it need to work on mobile? | Yes, it must work on a phone-sized screen (W8). |
| How is this tested? | A checklist in `specs/07-web-chat/tasks.md` ticked while trying it (minimum). |

## 8. Change log
- v1 (2026-12-23): first draft for Phase 2 Feature 7 (W1-W8).

