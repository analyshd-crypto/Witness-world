# Contracts (undeployed, not compiled here)

TRION Part 11/15 specifies Solidity signal-publication contracts and Vyper
validator-staking/token contracts. This repository ships documentation
sketches only.

- `ITRIONConsumer.sol` — signal consumer interface sketch.
- `ValidatorStaking.sol` — Solidity staking/slashing/dispute sketch for L4.9.
- `ValidatorStaking.vy` — Vyper version of the same sketch.

Nothing here is deployed, audited, or compiled on this machine (`solc` and
`forge` are not installed). The Vyper sketch has not been compiled either.
No token, staking, or payment contract is active in this build. The local
ledger uses WIT accounting units with `settlement: false`; any future on-chain
phase needs an audit, legal review (build prompt §11.6), and a formal
verification program (Part 13).
