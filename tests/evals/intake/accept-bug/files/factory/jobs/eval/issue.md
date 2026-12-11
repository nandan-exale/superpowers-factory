# page_count drops the last partial page

`page_count(items, size)` in pager.py returns the wrong number when the items don't divide evenly into pages.

Steps: call `page_count([1, 2, 3, 4, 5], 2)`.

Expected: 3, because `page([1, 2, 3, 4, 5], 3, 2)` returns `[5]`.

Actual: 2, so the last partial page is never counted.
