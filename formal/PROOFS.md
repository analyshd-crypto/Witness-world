# Proof sketches and limits

Nothing here is a machine-checked formal proof. No theorem prover or model
checker ran on this machine. The Haskell modules are pure models for review.

## Local arithmetic invariants

1. **Conservation non-negativity (L0.4).** For non-negative `previous`,
   `consumed`, and `transformed`, the app checks `total = previous + consumed
   - transformed` and reports `constraint_satisfied = transformed >= 0`.
   This is arithmetic bookkeeping, not a physical conservation law. The model
   `informationConservation` mirrors the arithmetic; it does not prove that
   information cannot be lost.
2. **Zero-love fitness (L0.6).** `evolutionaryFitness` multiplies four bounded
   factors, so `Love = 0` forces `Fitness = 0`. This follows from
   multiplication by zero once inputs are bounded.
3. **Trajectory review flag (L2.7).** The action payload records a candidate
   flag; it does not set a genesis-invalidated field or a manipulation alert.
   Clearing the lock appends an owner review entry and keeps the action entry
   unchanged. This is a local data-flow property tested in `tests/`, not a
   proof about all possible database writes.
4. **Diversity cancellation (L4.1).** For `corr_j in [-1, 1]`, the factor
   `d_j = 1 - corr_j` is zero at `corr_j = 1`. The weighted score therefore
   gives zero weight to a fully coordinated validator. The Python calculator
   enforces the range; the local BFT round is arithmetic over registered
   local validators, not a distributed protocol.
5. **Slash and dispute bounds (L4.9).** Slash rates are bounded in `[0, 1]`
   in the calculator, incident records store proposed amounts, and dispute
   resolution returns a bond flag without moving funds. The Solidity and
   Vyper contracts are sketches, not audited or compiled.

## TRION Part 13 claims not proved here

- Manipulation resistance (F1): depends on external attacker models and real
  behavioral history not available locally.
- Consensus safety/liveness (F2): requires a distributed validator set and a
  machine-checked protocol model (for example TLA+); not present.
- Quantum resistance (F4): the source's ontological argument is not a formal
  proof, and no post-quantum key lifecycle is deployed.
- Signal convergence (F5): depends on a consistent estimator over diverse
  independent models and realized outcomes; those data are not available.

External review and a proof-assistant or model-checker project are required
before treating any of those claims as verified.
