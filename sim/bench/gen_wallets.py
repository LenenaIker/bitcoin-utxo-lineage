"""Year-long wallets from the usage simulator, pickled for the input-limit
measurement."""

from __future__ import annotations

import pickle
import sys
import time
from pathlib import Path

from tgcsim.policies import WasabiAlone, WithTheGreyCow, profile_for
from tgcsim.scenario import CENTRAL
from tgcsim.world import simulate

out = Path(sys.argv[1])
seeds = [int(s) for s in sys.argv[2].split(",")]
wallets = {}
for policy in (WithTheGreyCow(), WasabiAlone()):
    for seed in seeds:
        start = time.monotonic()
        run = simulate(CENTRAL, policy, profile_for(CENTRAL.target), seed)
        w = run.world.wallet
        wallets[f"{policy.name}-{seed}"] = w
        print(
            policy.name,
            seed,
            len(w.unspent()),
            "unspent",
            f"{time.monotonic() - start:.0f}s",
            flush=True,
        )
out.write_bytes(pickle.dumps(wallets))
