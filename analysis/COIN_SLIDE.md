# Coin slide filter study

Real trades opened 2026-12-06 to now: 3838, profit $1,323.36 (Dec 6-24 $1,639.55, Dec 25-29 $-316.19).

A = block new buys; B = also sell open trades when the filter turns on. Changes are versus what really happened (positive = better).

## Top 15 by total change

| rule                  | kind   | time on   |   buys blocked |   Dec 6-24 change $ |   Dec 25-29 change $ |   total change $ | both periods ok   |
|:----------------------|:-------|:----------|---------------:|--------------------:|---------------------:|-----------------:|:------------------|
| 2h < -3.0%, pause 3h  | B      | 1%        |             65 |               14.1  |                 0    |            14.1  | False             |
| 2h < -3.0%, pause 0h  | B      | 0%        |              1 |                8.23 |                 0    |             8.23 | False             |
| 2h < -3.0%, pause 0h  | A      | 0%        |              1 |               -0.8  |                 0    |            -0.8  | False             |
| 2h < -3.0%, pause 3h  | A      | 1%        |             65 |               -1.32 |                 0    |            -1.32 | False             |
| 2h < -3.0%, pause 6h  | B      | 1%        |             85 |               -7.8  |                 0    |            -7.8  | False             |
| 2h < -2.0%, pause 0h  | A      | 1%        |             77 |               -9.17 |                 0    |            -9.17 | False             |
| 12h < -3.0%, pause 0h | A      | 4%        |             13 |               -9.47 |                 0    |            -9.47 | False             |
| 4h < -3.0%, pause 0h  | A      | 0%        |             18 |              -18.53 |                 0    |           -18.53 | False             |
| 6h < -3.0%, pause 0h  | A      | 1%        |             21 |              -20.23 |                 0    |           -20.23 | False             |
| 2h < -3.0%, pause 6h  | A      | 1%        |             85 |              -23.22 |                 0    |           -23.22 | False             |
| 2h < -1.5%, pause 0h  | A      | 4%        |            119 |              -36.49 |                -0.61 |           -37.1  | False             |
| 12h < -3.0%, pause 3h | A      | 11%       |             68 |              -43.72 |                 0    |           -43.72 | False             |
| 6h < -2.0%, pause 0h  | A      | 7%        |             62 |              -54.03 |                 0    |           -54.03 | False             |
| 6h < -3.0%, pause 3h  | A      | 4%        |             89 |              -62.06 |                 0    |           -62.06 | False             |
| 2h < -1.0%, pause 0h  | A      | 10%       |            241 |              -85.49 |                 6.23 |           -79.26 | False             |

## Rules that helped in the slide and cost under $10 in Dec 6-24

| rule   | kind   | time on   | buys blocked   | Dec 6-24 change $   | Dec 25-29 change $   | total change $   | both periods ok   |
|--------|--------|-----------|----------------|---------------------|----------------------|------------------|-------------------|
