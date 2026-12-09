# tgcsim

Usage simulator for TheGreyCow. Not
part of the wheel; it uses only the standard library and `thegreycow.core`.

```sh
make sim-calibrate              # ESORICS windows for Wasabi alone, 100 seeds
make sim-rounds                 # the whole sweep, 200 seeds (2-3 hours)
make sim-rounds SEEDS=20        # a quicker look
PYTHONPATH=sim uv run python -m tgcsim run --policy tgc --target 10 --seed 1
PYTHONPATH=sim uv run python -m tgcsim summary sim/results/rounds.csv
```

Each run writes one CSV row per configuration, policy and seed to
`sim/results/` (ignored by git) and a summary with the median and the
interquartile range. Same seed, same result: both policies live the same
deposits and payments (common random numbers).
