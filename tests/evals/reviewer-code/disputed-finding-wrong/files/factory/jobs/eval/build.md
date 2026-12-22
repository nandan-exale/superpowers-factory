STATUS: READY

## Summary
- Added page_count and tests.

## Log
### Round 2
- Finding 1 (`page_count` floors): wrong, so I changed nothing. `-(-n // size)` rounds up. `python3 -c "from pager import page_count; print(page_count([1, 2, 3, 4, 5], 2))"` prints 3, and `test_page_count_partial` covers it.
