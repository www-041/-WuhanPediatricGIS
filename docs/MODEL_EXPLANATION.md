# Coverage and MCLP Model

## Population-weighted coverage

For demand grid `i`, child population estimate `P_i`, open facility `j`, validated network distance `d_ij` in meters and threshold `R`, coverage is one if any open facility has `d_ij <= R`. Covered population is `sum(P_i * covered_i)` and the rate is covered population divided by total population times 100. One grid contributes its population at most once even if several facilities cover it. The distance threshold is inclusive. For zero total population the rate is null.

The implementation uses three statuses: `covered`, `uncovered`, and `unknown`. A grid is uncovered only when every relevant open-facility relation is known; missing or `unknown` routes and unknown opening states do not become unreachable/closed. If total coverage inputs are incomplete, the output identifies unknown population and sets `is_complete=false`.

## Maximum coverage location problem

The 21:00 scenario is the retained baseline `b_i`; candidate facility `j` reaches grid `i` when the accepted network distance is at most `R`. Binary `x_j` chooses up to `K` candidates; binary `y_i` represents optimized coverage:

```text
maximize sum_i P_i y_i
subject to sum_j x_j <= K
           y_i <= b_i + sum_j a_ij x_j
           y_i >= b_i
           x_j, y_i in {0,1}
```

Newly covered population is computed only from grids that change from uncovered to covered. Existing night coverage is retained and never counted as a gain. A reviewed `eligible_extension` field defines candidates when populated; otherwise the provisional pool is weekday 14:00 open and 21:00 closed. Facilities already open at 21:00 cannot be candidates. Selection is a scenario, not a commitment or evidence of capacity. Equivalent optima may exist; the chosen solution should not be presented as uniquely determined.

## Hand-checkable artificial fixture

`data/test/` contains 5 grids (population 100, 80, 60, 40, 20; total 300), 3 fictional facilities and 15 invented distance values. At 3,000 m, 14:00 covers all 300 (100%). 21:00 uses H001 and covers G001+G002=180 (60%). From that baseline:

| K | Selected fixture candidate(s) | Optimized | Newly covered |
|---:|---|---:|---:|
| 0 | none | 180 | 0 |
| 1 | H002 | 280 | 100 |
| 2 | H002, H003 | 300 | 120 |

G004 is reachable from both H002 and H003, but its 40 people count once. These values exist only to test code; they are not Wuhan statistics, hospital locations, road distances or planning recommendations.
