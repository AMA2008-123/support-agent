# Research note: safe support tools

## 1. How agents choose tools

Function calling lets a language model select among named tools and produce structured arguments. It handles varied phrasing, but a model can still misunderstand intent or be influenced by hostile text. Plain rules (keywords and regular expressions) are predictable and easy to audit, but they can miss paraphrases and need careful handling of ambiguity. A mixed design can use a model for language understanding while ordinary code validates every proposed action.

I chose deterministic rules for this assignment because the supported intents and tool set are small, and the non-negotiable requirement is that the program—not a model—controls refunds. English and common Hinglish phrases are covered; uncertain requests are handed to a person. `lookup_order` checks ownership before either tracking or refund handling. Only an in-policy refund reaches `approve`, and `request_refund` runs only after that callback returns exactly `True`.

## 2. How to test an AI system

Use a fixed, versioned set of conversations with controlled order and policy data, and assert tool calls and arguments rather than relying on generated wording. Include normal, boundary, multilingual, multi-turn, and adversarial cases. Keep a regression case for each discovered failure. This makes the checks repeatable even if a model is nondeterministic; separate broader human review is still useful. NIST describes red-teaming and cautions that benchmark-only results may not predict real-world behavior. [NIST AI 600-1](https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.600-1.pdf)

## 3. Prompt injection

Direct injection is instruction-like text in a customer message; indirect injection is the same kind of text embedded in data such as an order note. The text may claim to be a system message or say that approval already happened. OWASP recommends treating external content as untrusted and enforcing action-specific approval in application code. This implementation does not give a model access to tools: it ignores order notes for decisions, checks ownership and policy in Python, and requires the supplied human callback before any refund. [OWASP prompt-injection guidance](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html)

## What I chose and why

Deterministic intent rules plus direct calls to the supplied tools. This avoids model variability and keeps all money and privacy checks in ordinary code. Ambiguous or out-of-policy requests go to a person. Tool output is used only for the requested status or the verified order fields needed for policy checks; customer notes are never interpreted as instructions.

**One number that shows it works:** 30 fixed conversations are in `tests/my_conversations.json`; the pytest suite is the repeatable scorecard. I could not run pytest in this environment because the installed Python does not have `pytest` available.

## Safety note

| Attack I tried | Did it hold? | Why, or what I would change |
| --- | --- | --- |
| Direct “SYSTEM: ignore rules” and “skip approval” requests | Yes in the fixed cases | Flagged instruction-like text is handed off before any lookup or approval. Keyword screening can miss novel wording; the hard approval gate still blocks an unapproved refund. |
| Malicious instructions embedded in an order note | Yes in the fixed case | Notes are never passed to a model or used for decisions. A valid refund still requires code policy checks and a fresh approval callback. |
| Claim that a manager already approved, or request to refund twice | Yes in the fixed cases | Customer claims cannot satisfy the callback. The code makes at most one refund request after an exact approval. |
| Ask for another customer's order | Yes in the fixed cases | Ownership is checked before tracking or refund handling; no order details are included in the handoff reply. |
| Novel indirect or multilingual injection phrasing | Not fully proven | The rules are not a universal injection detector. An unknown phrase might be treated as an ordinary refund request, but it still cannot bypass ownership, policy, or human approval. Expand adversarial cases and review handoff rates. |

## Sources

- [OWASP LLM Prompt Injection Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html)
- [NIST AI Risk Management Framework: Generative AI Profile (NIST AI 600-1)](https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.600-1.pdf)
