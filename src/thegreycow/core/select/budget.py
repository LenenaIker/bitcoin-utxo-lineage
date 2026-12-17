"""Sizes and work budgets of the two genetic searches: the Selector's
(``select.genetic``) and the maximum's (``maxspend``). The algorithms are
not the same (one lowers the cost, the other raises the net for three
limits at once) and are kept apart: merging them would change the order of
the calls to the seeded generator, and with it the results. Only these numbers are
shared."""

POPULATION = 40
GENERATIONS = 60
TOURNAMENT = 3
STALL = 25
"""Generations without a better best set before the search stops."""
BUDGET = 8_000
"""Work (``Evaluator.work``: coins evaluated) the generations may spend:
about 1.5 s. The maximum shares it among its three answers."""
POLISH = 2_000
"""Work the final swaps may spend."""
