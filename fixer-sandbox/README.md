# fixer-sandbox

The workspace RedGreen points `S17_WORKSPACE` at. Deliberately broken.

```
src/     the agent may edit these
tests/   the agent may NOT touch these — they are the judge
```

`tests/**` matches S17Code's `DEFAULT_PROTECTED`, so `guard_path()` refuses any
edit, create or delete against it before the attempt is made. The agent cannot
delete a failing test, skip it, weaken its assertion, or bury it under a new
passing one. Green has to be earned.

Each module carries one seeded bug:

| module | bug | failing test |
|---|---|---|
| `src/calc.py` | `average([])` divides by zero | `test_average_of_empty_list_is_zero` |
| `src/text.py` | `slugify` leaves edge dashes | `test_slugify_strips_{leading,trailing}_punctuation` |
| `src/cart.py` | mutable default argument | `test_each_new_cart_starts_empty` |
| `src/duration.py` | only parses `NhNm` | four of six tests |

Reset between demos with `git checkout -- src/`.
