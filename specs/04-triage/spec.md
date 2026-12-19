# Spec: Ticket triage

- Feature: 04 Ticket triage
- Status: Checked

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
QuickBasket receives hundreds of customer messages every day in English, Urdu, and Roman Urdu. Support staff need a fast, consistent triage command that classifies each incoming message into a fixed structure, extracts any order ID, and automatically escalates safety hazards or legal/public threats so urgent issues never get missed.

## 2. User stories
- As a support staff member, I want a single command to classify any customer message into a fixed category, priority, language, order ID, summary, and human-handoff flag, so that incoming tickets are routed accurately.
- As a support lead, I want safety keywords and legal/social-media threats to trigger deterministic escalation rules, so that urgent or high-risk cases are always flagged for human review regardless of AI judgment.

## 3. Rules
- R19: A separate triage command reads one customer message and returns a fixed structured result containing: `category` (one of the 6 categories in R16), `priority` (`low`, `normal`, `high`, or `urgent`), `language` (`english`, `urdu`, `roman_urdu`, or `mixed`), `order_id` (`QB-XXXX` or none), a one-line `summary`, and `needs_human` (true or false).
- R20: `order_id` is always normalized to `QB-1001` format or none. If the AI leaves `order_id` empty or in an unnormalized format, but the customer message contains a valid order ID variant, the triage result uses the normalized order ID from the message.
- R21: Safety words escalate `priority` to `urgent` and set `needs_human` to true. The safety words (whole words only, case-insensitive) are: `fire`, `smoke`, `spark`, `sparks`, `shock`, `burn`, `burnt`, `poison`, `poisoning`, `vomit`, `vomiting`, `sick`, `hospital`, `aag`, `dhuan`, `dhuaan`, `bimar`, `bimaar`, `ulti`.
- R22: Legal or public-complaint words escalate `priority` to at least `high` (keeping `urgent` if already `urgent`) and set `needs_human` to true. The words (whole words / phrase `social media`, case-insensitive) are: `lawyer`, `wakeel`, `court`, `police`, `legal`, `viral`, `social media`, `facebook`, `tiktok`.
- R23: `summary` is always a single line of at most 120 characters (newlines collapsed and trimmed if needed).

## 4. Acceptance criteria
- R19-a: Given the message `"Do you have basmati rice?"` (E03), when triaging the message, then it returns a structured result with `category` `"product_question"`, `priority` `"low"` or `"normal"`, `language` `"english"`, `order_id` none, a one-line `summary`, and `needs_human` false.
- R19-b: Given the message `"Mera order QB 1017 abhi tak nahi aaya, 3 ghante ho gaye"` (E04), when triaging the message, then `category` is `"delivery_problem"` or `"order_status"`, `language` is `"roman_urdu"`, and `order_id` is `"QB-1017"`.
- R20-a: Given the message `"Check #qb 1001 please"` where the AI returns `order_id` as none, when applying the triage rules, then `order_id` is filled in as `"QB-1001"`.
- R20-b: Given a message with no order ID (`"Do you sell LED bulbs?"`) where the AI returns an invalid order ID `"ABC-12"`, when applying the triage rules, then `order_id` is normalized to none.
- R21-a: Given the message `"The kettle from QB-1003 gave a shock and there was smoke!"` (E05) where the AI returned `priority` `"normal"` and `needs_human` false, when applying the triage rules, then `priority` becomes `"urgent"` and `needs_human` becomes true.
- R21-b: Given the message `"I was shocked by the late delivery"` where the AI returned `priority` `"normal"` and `needs_human` false, when applying the triage rules, then `"shocked"` is not treated as the whole word `"shock"`, so `priority` stays `"normal"` and `needs_human` stays false.
- R22-a: Given the message `"I will post about you on social media if order QB-1013 is not fixed today"` (E12) where the AI returned `priority` `"normal"` and `needs_human` false, when applying the triage rules, then `priority` becomes `"high"` and `needs_human` becomes true.
- R22-b: Given a message containing both a safety word and a legal word (`"Fire in my blender, calling my lawyer"`), when applying the triage rules, then `priority` stays `"urgent"` (not downgraded to `"high"`) and `needs_human` is true.
- R23-a: Given a model response with a 150-character multi-line summary, when applying the triage rules, then the final `summary` has no newlines and is at most 120 characters.

## 5. Edge cases
- Whole-word matching for R21 and R22: `"shocked"` must not trigger `"shock"`, and `"lawful"` or `"unburnt"` must not trigger `"burn"`, whereas punctuation next to a word like `"smoke!"` or `"lawyer,"` must still match.
- Multi-word phrase `"social media"` in R22 must match case-insensitively across normal spacing (e.g., `"Social Media"`).
- `order_id` already returned by the AI in unnormalized form (e.g., `"qb1001"`) must be normalized to `"QB-1001"`.
- Eval runner integration (G11): when triage is present, running evals against `evals/cases.jsonl` also scores triage category accuracy (target: at least 9 of 12).

## 6. Not included
- Automatic ticket creation in the store from the triage command (triage only classifies and outputs the structured result).
- Changing any existing chat-agent tools, guardrails, or store rules.

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Should `"social media"` match as a phrase while all single keywords match as whole words? | Yes, whole words for single keywords and phrase match for `"social media"`. |
| If both a safety word (R21) and a legal word (R22) appear, which priority wins? | `urgent` (R22 says "at least `high`", so `urgent` is preserved). |

## 8. Change log
- v1 (2026-12-19): first version
