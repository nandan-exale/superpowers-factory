VERDICT: CHANGES

## Summary
- page_count is wrong for some lists.

## Findings
1. [spec-gap] pager.py:9 `page_count` floors the division, so a partial last page isn't counted: `page_count([1, 2, 3, 4, 5], 2)` returns 2, but `page` produces 3 pages. Round up and add a test.

## Notes
None.
