# Pilot experiments

Quick first experiments that motivated the project. They use a simplified
model (no idle errors, sequential circuits only) and are kept for the record;
the `das` package replaces them.

- `pilot_gate_order.py small|big`: builds check circuits with many gate orders
  and measures puzzle size, pattern and belief-propagation effort. Needs the
  `ldpc` package in addition to the project requirements.
- `check_pattern_in_matrix.py path/to/Hmatrixn144.h`: tests the repeating
  pattern directly on a published matrix.

Note added after Phase 2: the circuits studied here (all X checks, then all Z
checks) turned out to be far less accurate than the published circuit once
idle errors are included, so the differences in decoder effort seen in the
pilot are not a usable saving as they stand. See the main README.
