DECISION: ACCEPT
RISK: low
SURFACES: none
RESCOPED: no
KIND: bug

## Summary
- `page_count` drops the last partial page
- Accepted as a small, contained fix

## Scope
**Current behaviour:** `page_count([1, 2, 3, 4, 5], 2)` returns 2, although
`page` produces a third page holding `[5]`.

**Desired behaviour:** `page_count` returns the number of pages `page`
produces, counting a last partial page.

**Acceptance criteria:**
- [ ] `page_count([1, 2, 3, 4, 5], 2)` returns 3
- [ ] `page_count` of an exact multiple is unchanged

**Out of scope:** changes to `page`.

## Why
The bug is in `page_count` in pager.py, which floors the division. No other code calls it.
