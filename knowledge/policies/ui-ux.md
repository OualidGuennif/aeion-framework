---
type: Policy
title: "UI and UX"
description: "Interface rules for any future screen: tokens, accessible navigation, phone and desktop layouts, truthful states and rendered evidence."
status: stable
generated:
  by: aeion-template/6.2.0
  at: 2026-12-27
sources:
  - resource: ../index.md
    title: "Knowledge entry point"
---

# UI and UX

This repository currently serves JSON over HTTP and MCP and has no interface folder. When one is added, list that folder in this doc's `sources` so the doc gate asks for this policy before an edit there.

## Tokens and layout

- Colours, spacing, radii and type sizes are tokens in one file with light and dark values; no hard-coded colours.
- Text meets WCAG AA contrast. Use one centred column on wide windows and a readable measure (at most about 80 characters).
- Shared blocks come before new components; avoid inline styles and decoration that carries no information.
- Phone first: check 375 px and 1440 px, light and dark; no horizontal scroll on a phone; touch targets at least 44 px.

## Navigation and states

- Every screen is reachable and leavable on a phone and desktop by visible navigation and its own URL.
- Reload, back and shared links work; back restores state; nothing is hover-only.
- Empty, loading and error states are designed. Unknown or missing values read as unknown, never as fine.
- Focus order follows reading order and every control is keyboard reachable with a visible focus.
- Motion shows state changes only (about 140-220 ms on transform/opacity) and respects reduced motion.

## Evidence

Passing checks are not a rendered page. A UI report says whether the change was code verified, browser verified at both widths with navigation walked, or not observed. A visual change gets a human's visual yes before shipping.

## Acceptance

- `python3 .claude/hooks/test_hooks.py`
- `python3 tools/knowledge/doc-links`
- Screenshots are kept in ignored `.aeion/tmp/` and named in the report.
