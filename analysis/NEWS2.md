# Stock news replay study, part 2

10920 stock-days with news over the last 120 days (7224 with overnight news, 3696 during market hours). Wrongly tagged stories are excluded. Prices include a 0.05% spread each way. 'Avg' is the average result per trade; an idea counts as real when the older and newer columns are both positive.

## Each idea with its best exits

Bought at 10:00 for overnight news, 1 minute after the story for market-hours news.

| Idea · variant | Trades | Wins | Avg | Older 70% | Newer 30% |
|---|---|---|---|---|---|
| Earnings beat, gap up 2-15% · stop -2% / target +4%, hold 3 d | 22 | 41% | **+0.40%** | +0.48% (19) | -0.05% (3) |
| Earnings beat, gap up 2-15% · stop -2% / target +4%, hold 5 d | 22 | 41% | **+0.40%** | +0.48% (19) | -0.05% (3) |
| Earnings beat, gap up 2-15% · stop -2% / target +4%, hold 1 d | 22 | 45% | **+0.16%** | +0.36% (19) | -1.06% (3) |
| Earnings beat, gap up 2-15% · hold 3 days | 22 | 50% | **-0.01%** | +0.19% (19) | -1.30% (3) |
| Earnings beat, gap up 5-15% · hold 3 days | 11 | 73% | **+1.84%** | +1.82% (10) | +2.02% (1) |
| Earnings beat, gap up 5-15% · stop -2% / target +4%, hold 1 d | 11 | 55% | **+1.22%** | +1.55% (10) | -2.05% (1) |
| Earnings beat, gap up 5-15% · stop -2% / target +4%, hold 3 d | 11 | 55% | **+1.22%** | +1.55% (10) | -2.05% (1) |
| Earnings beat, gap up 5-15% · stop -2% / target +4%, hold 5 d | 11 | 55% | **+1.22%** | +1.55% (10) | -2.05% (1) |
| Good news overnight, gap up 3-15% · stop -3% / target +6%, hold 1 d | 509 | 48% | **+0.35%** | +0.45% (362) | +0.09% (147) |
| Good news overnight, gap up 3-15% · stop -4% / target +6%, hold 1 d | 509 | 50% | **+0.29%** | +0.38% (362) | +0.04% (147) |
| Good news overnight, gap up 3-15% · sell at close | 509 | 50% | **+0.22%** | +0.47% (362) | -0.40% (147) |
| Good news overnight, gap up 3-15% · stop -5% / target +10%, hold 1 d | 509 | 50% | **+0.21%** | +0.34% (362) | -0.11% (147) |
| Good news overnight, gap up 3-15% · stop -2% / target +4%, hold 3 d | 509 | 37% | **+0.05%** | +0.16% (362) | -0.25% (147) |
| Upgrade overnight, any gap under +5% · stop -3% / target +6%, hold 1 d | 579 | 45% | **-0.11%** | -0.07% (340) | -0.17% (239) |
| Upgrade overnight, any gap under +5% · stop -2% / target +4%, hold 1 d | 579 | 44% | **-0.13%** | -0.11% (340) | -0.17% (239) |
| Upgrade overnight, any gap under +5% · stop -4% / target +6%, hold 1 d | 579 | 46% | **-0.15%** | -0.10% (340) | -0.22% (239) |
| Upgrade overnight, any gap under +5% · stop -2% / target +4%, hold 3 d | 579 | 37% | **-0.17%** | -0.11% (340) | -0.26% (239) |
| Good news overnight, gap under +1% · stop -2% / target +4%, hold 1 d | 2562 | 40% | **-0.23%** | -0.18% (1778) | -0.35% (784) |
| Good news overnight, gap under +1% · stop -8% / target +15%, hold 1 d | 2562 | 44% | **-0.24%** | -0.17% (1778) | -0.41% (784) |
| Good news overnight, gap under +1% · stop -3% / target +6%, hold 1 d | 2562 | 42% | **-0.25%** | -0.21% (1778) | -0.34% (784) |
| Good news overnight, gap under +1% · stop -2% / target +4%, hold 3 d | 2562 | 35% | **-0.25%** | -0.15% (1778) | -0.48% (784) |
| Bad news overnight, gap down 5%+ · hold 3 days | 214 | 36% | **+27.28%** | +44.43% (140) | -5.16% (74) |
| Bad news overnight, gap down 5%+ · hold 5 days | 214 | 39% | **+23.33%** | +38.82% (140) | -5.98% (74) |
| Bad news overnight, gap down 5%+ · stop -8%, no target, hold 5 | 214 | 34% | **+0.51%** | +1.48% (140) | -1.33% (74) |
| Bad news overnight, gap down 5%+ · stop -8%, no target, hold 3 | 214 | 33% | **+0.22%** | +1.04% (140) | -1.33% (74) |
| Bad news overnight, gap down 5%+ · stop -2% / target +4%, hold 3 d | 214 | 29% | **-0.38%** | -0.33% (140) | -0.46% (74) |
| Bad news overnight, gap down 10%+ · hold 3 days | 91 | 32% | **+66.33%** | +95.08% (66) | -9.56% (25) |
| Bad news overnight, gap down 10%+ · hold 5 days | 91 | 37% | **+58.02%** | +82.92% (66) | -7.73% (25) |
| Bad news overnight, gap down 10%+ · stop -8%, no target, hold 5 | 91 | 33% | **+2.46%** | +3.27% (66) | +0.32% (25) |
| Bad news overnight, gap down 10%+ · stop -8%, no target, hold 3 | 91 | 30% | **+2.24%** | +3.25% (66) | -0.44% (25) |
| Bad news overnight, gap down 10%+ · stop -2% / target +4%, hold 3 d | 91 | 30% | **-0.32%** | -0.56% (66) | +0.30% (25) |
| Any news overnight, gap down 5%+ · hold 3 days | 314 | 40% | **+18.42%** | +28.77% (213) | -3.39% (101) |
| Any news overnight, gap down 5%+ · hold 5 days | 314 | 41% | **+15.47%** | +24.96% (213) | -4.54% (101) |
| Any news overnight, gap down 5%+ · stop -8%, no target, hold 5 | 314 | 35% | **+0.29%** | +1.03% (213) | -1.25% (101) |
| Any news overnight, gap down 5%+ · stop -8%, no target, hold 3 | 314 | 35% | **+0.16%** | +0.77% (213) | -1.12% (101) |
| Any news overnight, gap down 5%+ · stop -2% / target +4%, hold 3 d | 314 | 29% | **-0.39%** | -0.38% (213) | -0.41% (101) |
| Any news overnight, gap up 8%+ · hold 3 days | 193 | 44% | **+37.27%** | -1.23% (122) | +103.43% (71) |
| Any news overnight, gap up 8%+ · hold 5 days | 193 | 44% | **+33.17%** | -2.80% (122) | +94.99% (71) |
| Any news overnight, gap up 8%+ · stop -8%, no target, hold 5 | 193 | 34% | **+1.40%** | +1.01% (122) | +2.07% (71) |
| Any news overnight, gap up 8%+ · stop -8%, no target, hold 1 | 193 | 46% | **+1.28%** | +0.96% (122) | +1.83% (71) |
| Any news overnight, gap up 8%+ · stop -2% / target +4%, hold 3 d | 193 | 38% | **+0.20%** | +0.34% (122) | -0.05% (71) |
| Bad news in market hours, down 5%+ · stop -8%, no target, hold 5 | 114 | 46% | **+1.45%** | +1.50% (83) | +1.33% (31) |
| Bad news in market hours, down 5%+ · stop -5% / target +10%, hold 5 d | 114 | 45% | **+1.16%** | +1.35% (83) | +0.64% (31) |
| Bad news in market hours, down 5%+ · stop -8% / target +15%, hold 5 d | 114 | 46% | **+1.09%** | +1.23% (83) | +0.73% (31) |
| Bad news in market hours, down 5%+ · stop -5% / target +10%, hold 3 d | 114 | 46% | **+0.97%** | +1.04% (83) | +0.75% (31) |
| Bad news in market hours, down 5%+ · stop -2% / target +4%, hold 3 d | 114 | 38% | **+0.17%** | +0.26% (83) | -0.06% (31) |
| Bad news in market hours, down 8%+ · stop -8%, no target, hold 5 | 61 | 39% | **+1.48%** | +0.33% (44) | +4.47% (17) |
| Bad news in market hours, down 8%+ · stop -8% / target +15%, hold 5 d | 61 | 39% | **+1.05%** | +0.25% (44) | +3.12% (17) |
| Bad news in market hours, down 8%+ · stop -5% / target +10%, hold 5 d | 61 | 39% | **+1.04%** | +0.68% (44) | +1.97% (17) |
| Bad news in market hours, down 8%+ · stop -5% / target +10%, hold 3 d | 61 | 43% | **+0.96%** | +0.72% (44) | +1.58% (17) |
| Bad news in market hours, down 8%+ · stop -2% / target +4%, hold 3 d | 61 | 33% | **-0.04%** | -0.08% (44) | +0.07% (17) |
| Any news in market hours, down 5%+ · hold 5 days | 195 | 48% | **+1.37%** | +0.41% (140) | +3.82% (55) |
| Any news in market hours, down 5%+ · hold 3 days | 195 | 55% | **+1.16%** | +0.84% (140) | +1.97% (55) |
| Any news in market hours, down 5%+ · stop -8%, no target, hold 3 | 195 | 51% | **+0.95%** | +0.78% (140) | +1.40% (55) |
| Any news in market hours, down 5%+ · stop -8%, no target, hold 5 | 195 | 44% | **+0.92%** | +0.75% (140) | +1.34% (55) |
| Any news in market hours, down 5%+ · stop -2% / target +4%, hold 3 d | 195 | 38% | **+0.19%** | +0.31% (140) | -0.11% (55) |
| Good news in market hours (part 1 rule) · stop -2% / target +4%, hold 5 d | 2281 | 35% | **-0.17%** | -0.10% (1682) | -0.38% (599) |
| Good news in market hours (part 1 rule) · stop -2% / target +4%, hold 3 d | 2281 | 36% | **-0.18%** | -0.12% (1682) | -0.36% (599) |
| Good news in market hours (part 1 rule) · stop -2% / target +4%, hold 1 d | 2281 | 41% | **-0.18%** | -0.13% (1682) | -0.33% (599) |
| Good news in market hours (part 1 rule) · stop -8%, no target, hold 3 | 2281 | 45% | **-0.21%** | -0.17% (1682) | -0.32% (599) |

## Best time to buy after overnight news (stop -5% / target +10%, hold 3 days)

| Idea · variant | Trades | Wins | Avg | Older 70% | Newer 30% |
|---|---|---|---|---|---|
| Bad news, gap down 5%+ · bought 9:31 | 214 | 34% | **-0.60%** | -0.06% (140) | -1.64% (74) |
| Bad news, gap down 5%+ · bought 9:45 | 214 | 34% | **-0.78%** | -0.61% (140) | -1.11% (74) |
| Bad news, gap down 5%+ · bought 10:00 | 214 | 32% | **-0.81%** | -0.78% (140) | -0.85% (74) |
| Bad news, gap down 5%+ · bought 10:30 | 214 | 34% | **-0.71%** | -0.92% (140) | -0.31% (74) |
| Earnings beat, gap up 2-15% · bought 9:31 | 22 | 41% | **+0.10%** | +0.46% (19) | -2.19% (3) |
| Earnings beat, gap up 2-15% · bought 9:45 | 22 | 36% | **-0.39%** | +0.02% (19) | -3.02% (3) |
| Earnings beat, gap up 2-15% · bought 10:00 | 22 | 36% | **-1.13%** | -0.81% (19) | -3.11% (3) |
| Earnings beat, gap up 2-15% · bought 10:30 | 22 | 41% | **-1.05%** | -0.77% (19) | -2.82% (3) |
| Good news, gap up 3-15% · bought 9:31 | 509 | 40% | **+0.04%** | -0.23% (362) | +0.72% (147) |
| Good news, gap up 3-15% · bought 9:45 | 509 | 43% | **+0.16%** | +0.16% (362) | +0.15% (147) |
| Good news, gap up 3-15% · bought 10:00 | 509 | 43% | **+0.10%** | +0.09% (362) | +0.10% (147) |
| Good news, gap up 3-15% · bought 10:30 | 509 | 42% | **+0.09%** | +0.36% (362) | -0.55% (147) |

## Price filter (bounce ideas, stop -5% / target +10%, hold 3 days)

| Idea · variant | Trades | Wins | Avg | Older 70% | Newer 30% |
|---|---|---|---|---|---|
| Overnight bad news, gap down 5%+ · under $5 | 68 | 32% | **-0.13%** | -1.21% (40) | +1.41% (28) |
| Overnight bad news, gap down 5%+ · $5-20 | 58 | 28% | **-1.57%** | -1.15% (41) | -2.60% (17) |
| Overnight bad news, gap down 5%+ · over $20 | 88 | 34% | **-0.82%** | -0.24% (59) | -2.01% (29) |
| Market-hours bad news, down 5%+ · $5-20 | 20 | 45% | **+0.66%** | +1.88% (16) | -4.24% (4) |
| Market-hours bad news, down 5%+ · over $20 | 88 | 48% | **+1.03%** | +0.92% (63) | +1.29% (25) |

## Overnight news by type (bought 10:00, stop -5% / target +10%, hold 3 days)

| Idea · variant | Trades | Wins | Avg | Older 70% | Newer 30% |
|---|---|---|---|---|---|
| FDA / regulator · bad | 29 | 34% | **-0.75%** | -0.92% (20) | -0.35% (9) |
| FDA / regulator · good | 275 | 41% | **-0.24%** | -0.18% (174) | -0.35% (101) |
| FDA / regulator · mixed | 9 | 22% | **-1.95%** | -3.21% (7) | +2.45% (2) |
| buyback / dividend · good | 430 | 43% | **-0.20%** | -0.01% (288) | -0.60% (142) |
| buyout / merger · bad | 272 | 41% | **-0.13%** | +0.14% (175) | -0.61% (97) |
| buyout / merger · good | 78 | 41% | **-0.35%** | -0.21% (57) | -0.71% (21) |
| buyout / merger · mixed | 20 | 40% | **-0.29%** | +0.00% (10) | -0.59% (10) |
| contract / order · bad | 15 | 60% | **+1.12%** | +0.27% (10) | +2.83% (5) |
| contract / order · good | 214 | 43% | **-0.42%** | -0.22% (155) | -0.95% (59) |
| coverage start · good | 487 | 38% | **-0.60%** | -0.45% (337) | -0.94% (150) |
| earnings beat · good | 25 | 60% | **+0.74%** | +0.36% (22) | +3.50% (3) |
| guidance raise · good | 56 | 55% | **+0.71%** | +0.43% (49) | +2.69% (7) |
| other · bad | 2716 | 40% | **-0.47%** | -0.42% (1905) | -0.59% (811) |
| other · good | 445 | 42% | **-0.11%** | +0.01% (340) | -0.48% (105) |
| other · mixed | 10 | 40% | **-1.87%** | -2.02% (7) | -1.50% (3) |
| partnership · bad | 31 | 55% | **+0.22%** | +0.73% (17) | -0.39% (14) |
| partnership · good | 199 | 47% | **-0.02%** | +0.32% (143) | -0.87% (56) |
| price jump headline · bad | 12 | 50% | **-0.30%** | +0.64% (9) | -3.13% (3) |
| price jump headline · good | 112 | 45% | **+0.05%** | -0.57% (74) | +1.26% (38) |
| price target raise · good | 941 | 44% | **-0.35%** | -0.27% (707) | -0.58% (234) |
| top pick · good | 12 | 33% | **-1.01%** | -0.48% (7) | -1.75% (5) |
| trial results · bad | 64 | 41% | **-0.35%** | +0.31% (42) | -1.61% (22) |
| trial results · good | 100 | 38% | **-0.19%** | -0.94% (69) | +1.46% (31) |
| trial results · mixed | 19 | 53% | **+1.22%** | +0.19% (9) | +2.14% (10) |
| upgrade · good | 635 | 43% | **-0.32%** | -0.34% (379) | -0.29% (256) |

## How often each idea happens

- Earnings beat, gap up 2-15%: 0.3 a trading day
- Earnings beat, gap up 5-15%: 0.1 a trading day
- Good news overnight, gap up 3-15%: 6.1 a trading day
- Upgrade overnight, any gap under +5%: 7.0 a trading day
- Good news overnight, gap under +1%: 30.9 a trading day
- Bad news overnight, gap down 5%+: 2.6 a trading day
- Bad news overnight, gap down 10%+: 1.1 a trading day
- Any news overnight, gap down 5%+: 3.8 a trading day
- Any news overnight, gap up 8%+: 2.3 a trading day
- Bad news in market hours, down 5%+: 1.4 a trading day
- Bad news in market hours, down 8%+: 0.7 a trading day
- Any news in market hours, down 5%+: 2.3 a trading day
- Good news in market hours (part 1 rule): 27.5 a trading day
