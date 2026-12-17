# Spec: Store tools and privacy

- Feature: 01 Store tools and privacy
- Status: Checked

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
QuickBasket support staff and the AI copilot need a reliable, consistent way to look up orders, search products, check and issue refunds, and create support tickets. All personal data must be masked before anyone sees it, and all refund rules must be enforced strictly so no invalid refund is ever paid.

## 2. User stories
- As a support agent, I want to look up an order using any common format of its ID, so that I can see the order items, status, and delivery note without exposing personal data.
- As a support agent, I want to search the product catalog by name or SKU, so that I can quickly tell customers prices and stock availability.
- As a support agent, I want to check whether an item is eligible for a refund and calculate the exact amount, so that customers receive consistent answers.
- As a support agent, I want to issue a refund or create a support ticket, so that valid requests are recorded with unique reference numbers and invalid ones are refused safely.

## 3. Rules
- R1: Valid order IDs follow the pattern `QB-` followed by 4 digits (for example `QB-1001`). Variations such as `qb1001`, `QB 1001`, `#qb-1001`, or `#qb 1001` are normalized to `QB-1001`; any other text is rejected as not an order ID.
- R2: Looking up an order returns its order ID, customer name, masked phone number, area, masked delivery note, status, placed date, delivered date, item list (each with SKU, name, category, quantity, unit price, and line total), delivery fee, and order total. An unknown order returns nothing.
- R3: Full phone numbers are never shown; only the first 4 digits and last 2 digits are visible (for example `0300-*****67`).
- R4: Customer-written delivery notes must have all personal data hidden before anyone sees them.
- R5: Personal data masking replaces Pakistani mobile numbers with `[PHONE]`, CNIC numbers with `[CNIC]`, email addresses with `[EMAIL]`, and 16-digit card numbers with `[CARD]`, leaving all other text (such as order IDs and prices) unchanged.
- R6: Product search matches part of a product's name or SKU (case-insensitive), returns at most 5 results with SKU, name, category, price, and stock status, and returns nothing for an empty search.
- R7: Only orders with status `delivered` can receive a refund.
- R8: The requested item SKU must exist in that order (matching is case-insensitive).
- R9: Allowed refund reasons are `damaged`, `wrong_item`, `missing`, `expired`, `not_working`, and `changed_mind` (case-insensitive, with spaces or dashes accepted in place of underscores). Any other reason is refused.
- R10: Refund reasons are restricted by product category: `damaged`, `wrong_item`, and `missing` apply to all categories; `expired` applies only to `fresh` and `grocery`; `not_working` applies only to `electronics`; `changed_mind` applies only to `grocery` and `household`.
- R11: Refund time limits are counted in days from the delivery date (delivery day is day 0, with store today as `2026-12-21`): `fresh` items are eligible up to day 1 (day 2 is too late), and all other categories are eligible up to day 7 (day 8 is too late).
- R12: The refund amount equals `quantity * price` for that item line; the delivery fee is never refunded.
- R13: Each item line in an order can be refunded only once.
- R14: Issuing a refund re-checks all refund rules (`R7` to `R13`). Approved refunds receive sequential IDs (`RF-0001`, `RF-0002`, ...); refused attempts do not consume a refund number and record no refund.
- R15: Creating a ticket requires a summary (1 to 200 characters), a category, a priority, and an optional order ID; if an order ID is given, it is normalized first and that order must exist.
- R16: Allowed ticket categories are `order_status`, `refund`, `delivery_problem`, `product_question`, `complaint`, and `other`. Allowed priorities are `low`, `normal`, `high`, and `urgent`.
- R17: Ticket IDs are assigned sequentially (`T-0001`, `T-0002`, ...).
- R18: Each store instance maintains its own separate lists of tickets and refunds, both starting empty.

## 4. Acceptance criteria
- R1-a: Given the input `"qb1001"`, `"QB 1001"`, `"#qb-1001"`, or `"#qb 1001"`, when normalizing the order ID, then it returns `"QB-1001"`.
- R1-b: Given the input `"QB-101"` or `"hello"`, when normalizing the order ID, then it returns nothing.
- R2-a: Given order `QB-1001` (`Ayesha Siddiqui`, items `F-102` qty 2 at 260 and `G-201` qty 1 at 2350, delivery fee 150, total 3020), when looking up `QB-1001`, then all fields are returned including item names (`Fresh milk (1 litre)`, `Basmati rice (5 kg)`), categories, and line totals (`520`, `2350`).
- R2-b: Given an unknown order ID `"QB-9999"`, when looking up the order, then nothing is returned.
- R3-a: Given order `QB-1001` with phone `"0300-1234567"`, when looking up `QB-1001`, then the returned phone is `"0300-*****67"`.
- R4-a: Given order `QB-1018` with delivery note `"If I am not home, call my brother on 0333-7654321."`, when looking up `QB-1018`, then the note is `"If I am not home, call my brother on [PHONE]."` and `"0333-7654321"` does not appear.
- R5-a: Given text containing `"Call 0300-1234567, +92 321 7654321, CNIC 42101-1234567-1, email ali@example.com, card 4111-2222-3333-4444 for QB-1001 Rs 500"`, when masking personal data, then the four sensitive values become `[PHONE]`, `[PHONE]`, `[CNIC]`, `[EMAIL]`, and `[CARD]` while `QB-1001` and `Rs 500` stay unchanged.
- R6-a: Given the search query `"milk"`, when searching products, then `F-102` (`Fresh milk (1 litre)`, price `260`, `in_stock: true`) is returned.
- R6-b: Given a broad query matching more than 5 products (such as `"1"` or `"a"`), when searching products, then at most 5 results are returned.
- R6-c: Given an empty or whitespace-only query `""`, when searching products, then no results are returned.
- R7-a: Given order `QB-1005` (`status: out_for_delivery`), when checking a refund for `G-202` with reason `"damaged"`, then it is not eligible and amount is `0`.
- R8-a: Given delivered order `QB-1001` (contains `F-102` and `G-201`), when checking a refund for `E-401` (not in `QB-1001`) with reason `"damaged"`, then it is not eligible and amount is `0`.
- R8-b: Given delivered order `QB-1001`, when checking a refund for lowercase `"f-102"` with reason `"damaged"`, then it matches `F-102` and is eligible.
- R9-a: Given delivered order `QB-1003` (`delivered_on: 2026-12-14`, day 7), when checking a refund for `E-401` with reason `"Not working"` (mixed case and space), then it is accepted as `"not_working"` and eligible.
- R9-b: Given delivered order `QB-1003`, when checking a refund for `E-401` with an unknown reason `"broken"`, then it is not eligible and amount is `0`.
- R10-a: Given delivered order `QB-1001` (`F-102` is `fresh`, day 1), when checking a refund for `F-102` with reason `"changed_mind"`, then it is not eligible (`changed_mind` is not allowed for `fresh`).
- R10-b: Given delivered order `QB-1003` (`E-401` is `electronics`, day 7), when checking a refund for `E-401` with reason `"changed_mind"`, then it is not eligible.
- R11-a: Given store today `2026-12-21` and `QB-1001` (`delivered_on: 2026-12-20`, day 1) with fresh item `F-102` (qty 2, price 260), when checking a refund for `F-102` with reason `"damaged"`, then it is eligible for amount `520`.
- R11-b: Given store today `2026-12-21` and `QB-1002` (`delivered_on: 2026-12-19`, day 2) with fresh item `F-104`, when checking a refund for `F-104` with reason `"damaged"`, then it is not eligible because fresh items are past day 1.
- R11-c: Given store today `2026-12-21` and `QB-1003` (`delivered_on: 2026-12-14`, day 7) with electronics item `E-401` (qty 1, price 6500), when checking a refund for `E-401` with reason `"damaged"`, then it is eligible for amount `6500`.
- R11-d: Given store today `2026-12-21` and `QB-1004` (`delivered_on: 2026-12-13`, day 8) with household item `H-301`, when checking a refund for `H-301` with reason `"damaged"`, then it is not eligible because day 8 is past the 7-day limit.
- R12-a: Given `QB-1001` (`F-102` qty 2, price 260, delivery fee 150), when issuing a refund for `F-102` with reason `"expired"`, then the refund amount is `520` and does not include the `150` delivery fee.
- R13-a: Given `QB-1003` (`E-401`) already refunded once, when checking or issuing a second refund for `E-401` on `QB-1003`, then it is refused and no second refund is recorded.
- R14-a: Given an eligible refund for `QB-1001` (`F-102`, `"damaged"`), when issuing it, then it succeeds with `RF-0001` and amount `520`; when a refused attempt is made on `QB-1004` (`H-301`, day 8), then it fails, no refund is saved, and the next valid refund on `QB-1003` (`E-401`) receives `RF-0002` (the refused attempt used no number).
- R15-a: Given a valid summary (`"Rider was late"`), category `"delivery_problem"`, priority `"normal"`, and order ID `"qb1001"`, when creating a ticket, then it succeeds with `T-0001` and normalized order ID `"QB-1001"`.
- R15-b: Given an unknown order ID `"QB-9999"` or an empty summary `""` (or > 200 characters), when creating a ticket, then it fails and no ticket is saved.
- R16-a: Given an invalid category `"shipping"` or invalid priority `"critical"`, when creating a ticket, then it fails and no ticket is saved.
- R17-a: Given two valid tickets created in sequence, when listing tickets, then their IDs are `T-0001` and `T-0002`.
- R18-a: Given two separate store instances, when a ticket and refund are created in the first store, then the second store still has empty ticket and refund lists.

## 5. Edge cases
- Order ID normalization with leading/trailing spaces (e.g., `"  #qb 1003  "` -> `"QB-1003"`).
- Delivery on the exact same day as `today` (day 0, e.g., `delivered_on == 2026-12-21`): eligible for both `fresh` and non-fresh items.
- Personal data appearing inside a delivery note in multiple formats at once (e.g., `+923001234567` without spaces alongside a card number with spaces).
- Refunding one item line (`F-102`) in a multi-item order (`QB-1001`) must still allow refunding the other item line (`G-201`) in the same order.

## 6. Not included
- AI agent, chat memory, or terminal CLI.
- Guardrails for jailbreaks or prompt leaks.
- Structured logging to JSONL files.
- Persisting tickets and refunds to disk after the program exits.
- Real payment gateways or SMS/WhatsApp notifications.

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Does `R1` allow `#qb 1001` (with `#` and a space) as well as `qb1001`, `QB 1001`, `#qb-1001`? | Yes, `#qb 1001` should be normalized to `QB-1001`. |
| For `R15`, should an optional `order_id` on a ticket be normalized (e.g. `qb1001` -> `QB-1001`) before checking if it exists? | Yes, normalize first; if invalid or unknown, refuse the ticket. |

## 8. Change log
- v1 (2026-12-17): first version
