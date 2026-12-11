# I01.04-sensitivity: Practice Guide 3.6 sensitivity tests

Each scenario changes one input from I01.04 (C94's calibration with the fixed final
assignment) and is compared with `BASE` (I01.04 re-run unchanged in this set). Copied
from `C94-sensitivity`, which ran nothing: the stock assignment's HOT toll bug would
have made `HOTPRICE_P25` meaningless. Expected responses and ranges are in each YAML's
`expected:` and were committed before any test ran (Practice Guide 3.6, rule 1).

| Scenario | Change | Ready to run |
|---|---|---|
| `BASE` | none | yes |
| `AOC_P25`, `AOC_M25` | `AOC_Auto` ±25% | yes |
| `FARE_P25` | `FARE_DISCOUNT` 0.54 -> 0.675 | yes |
| `HOTPRICE_P25` | `HOT_Toll_Min` / `HOT_Toll_Max` +25% | yes |
| `TELEWORK_P5` | `hybrid_adj_factor` x1.5 (tune after `BASE`) | yes, starting value |
| `HEADWAY_FR50` | FrontRunner headways halved | after step 1 |
| `LANES_I15DAVIS` | I-15 Davis County +1 lane each direction | after step 2 |
| `GROWTH_DAYBREAK` | +10% households and jobs in one district | after step 3 |

```bash
tdmcalib scenario validate --set I01.04-sensitivity
tdmcalib scenario run --set I01.04-sensitivity --scenario BASE
tdmcalib scenario run-set --set I01.04-sensitivity --only BASE,AOC_P25,AOC_M25,FARE_P25,HOTPRICE_P25,TELEWORK_P5
```

## Inputs still to build

Built files go in `custom-tdm-inputs/sensitivity/` (small text inputs are committed;
a network copy is excluded like the other master network files).

1. **`Lin_2023_FR50/`**: copy the TDM's `1_Inputs/4_Transit/Lin_2023/`, then halve every
   `HEADWAY` value on the FrontRunner lines.
2. **`WFv1000_MasterNet_20260430_sfac_cfac_I15DAVIS.net`**: copy I01.04's master network
   and add one to the 2023 lane field on the I-15 links between Farmington (US-89) and
   the Salt Lake County line, both directions. Record the link list and the added
   lane-miles here (the elasticity's denominator).
3. **`SE_2023_GROWTH_DAYBREAK.csv`**: copy `1_Inputs/2_SEData/WFRC/SE_2023.csv` and
   scale households, population, and jobs by 1.10 in the chosen district's TAZs. Record
   the TAZ list here.

## Metrics named in `expected:`

Measured as the scenario's change from `BASE`: percent change (`pct_change`), or that
divided by `input_pct_change` (`elasticity`).

| Metric | Measure |
|---|---|
| `vmt_region` | Daily VMT, whole model area |
| `vmt_peak_vs_offpeak` | Peak (AM + PM) VMT change minus off-peak (MD + EV) VMT change |
| `transit_share`, `walk_bike_share` | Regional mode share of person trips |
| `transit_boardings` | Daily linked transit trips, all modes |
| `transit_trips_bus_vs_rail` | Bus change minus rail change |
| `corridor_boardings` | Daily boardings on the changed lines |
| `corridor_volume`, `parallel_volume` | Daily volume on the changed links / on the named parallel routes |
| `managed_lane_volume`, `parallel_gp_volume` | Daily HOT lane volume / general-purpose lanes alongside |
| `district_trips` | Productions plus attractions in the scaled district |
| `hbw_trips` | Daily home-based work trips |

Results aren't summarized on the site yet: that needs a scenario report cache and a
loader for these metrics (see Practice Guide 3.6 for the rating rule).
