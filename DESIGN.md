# Staleaway design

## References (inspected through TastefulKit MCP, December 2026)

- Landing: Buttondown, https://tastefulkit.com/designs/08a5687d-f558-44bc-bf59-a728040d1d2f/
  Heavy black editorial headlines, a narrow reading column, pale-yellow note blocks, one pill action, flat surfaces.
- Settings: Shadcn Admin, https://tastefulkit.com/designs/cfb705b1-ae2a-4c97-b375-15e5660e40f1/
  Section navigation on the left, a label and one line of helper text per field.
- Billing: Tabler, https://tastefulkit.com/designs/e7108a57-f56b-4517-950c-20d7e49b65dd/
  Plan card with a status badge and the renewal date.

Carry over principles, never the sources' branding, artwork, copy or code.

## Idea

Stale facts are marked with a yellow highlighter. Reviewed things are green. Everything else is ink on warm paper.
Use the highlighter (`.sa-mark`, `.sa-note`, `.sa-badge-stale`) only for "this needs a look"; do not use it as decoration.

## Tokens (`frontend/src/styles/index.css`)

- Paper `#fbfaf6`, surface `#ffffff`, ink `#14171a`, muted text `#56606b`, lines `#e4e0d5` / `#c9c4b6`.
- Action green `#0f7b4f` (hover `#0a5c3a`, tint `#e3f3ea`). White text on it passes AA.
- Highlighter `#fff1a1` (tint `#fff9d6`). Danger `#b42318`.
- One typeface: self-hosted Bricolage Grotesque variable (OFL, `vendors/fonts`). Weight 800 with tight tracking for headings, 400-700 for text. No remote fonts.
- Radius 14px for cards, 10px for inputs, full pill for buttons. Hard 8px ink shadow only on hero objects (browser mock, plan card, modal).

## Components

- Buttons: `.sa-button` (green pill, primary action, one per view), `.sa-button-secondary`, `.sa-button-dark`, `.sa-button-small`, `.sa-icon-button`.
- Forms: wrap each control in `.sa-field` with a visible `<label>`, optional `.sa-help`, `.sa-error`. Inputs inside `<main>` are styled by element; do not add utility classes for borders or focus.
- Surfaces: `.sa-card`, `.sa-note`, `.sa-badge(-fresh|-stale|-danger)`, `.sa-progress`, `.sa-table` in `.sa-table-wrap`, `.sa-alert(-error|-success|-warn)`.
- Marketing: `.sa-hero`, `.sa-section` (+ `.sa-section-alt`), `.sa-section-head`, `.sa-prose`, `.sa-steps`, `.sa-plan`, `.sa-faq`, `.sa-linkgrid`, `.sa-final`.
- App: `.sa-app-shell`, `.sa-page-head`, `.sa-stats`, `.sa-list` / `.sa-list-row`, `.sa-empty`, `.sa-settings` with `.sa-settings-nav`, `.sa-modal`.
- Agent setup: `components/agent_prompt.html` (`.sa-agent`) is the one copy-prompt card; its text is `components/agent_prompt_text.txt`. Reuse it rather than writing another snippet.
- Guides, audience pages and free tools keep their `sa-tool-*` / `sa-planner*` markup and are styled centrally.

## Rules

- Landing order: hero with the waitlist form, the problem in prose, what a review catches, three steps, the email, what it does and does not do, pricing, FAQ, free tools, audiences, closing form.
- Copy states what the product does. No invented testimonials, counts or guarantees.
- Mobile: single column below 760px, navigation collapses to the menu button, no horizontal document overflow at 390px.
- Keep semantic labels, visible focus, reduced-motion support and AA contrast.
- Stimulus hooks (`data-controller`, `data-*-target`, `data-action`) are behavior. Restyle around them.
