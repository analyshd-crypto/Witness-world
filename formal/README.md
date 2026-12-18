# Formal artefacts (not compiled here)

This folder holds Haskell models and proof sketches for TRION's core
arithmetic and invariants. They are artefacts for review, not machine-checked
proofs. This machine has no GHC, Cabal, Stack, Lean, Coq, or TLA+ toolchain,
so nothing in `formal/` has been compiled or checked.

- `Trion/Core.hs` — pure Haskell models of the conservation, entropy,
  physical-richness, genesis-confidence, fitness, diversity-weighted
  consensus, slashing, and dispute arithmetic.
- `Trion/Invariants.hs` — executable property names and statements for the
  invariants the implementation expects.
- `PROOFS.md` — proof sketches and an explicit list of what is not proved.

The TRION Part 13 proof claims (manipulation resistance, consensus safety,
quantum resistance, signal convergence) are not formal proofs in this
repository. They stay research claims until a proof assistant or model checker
checks them.
