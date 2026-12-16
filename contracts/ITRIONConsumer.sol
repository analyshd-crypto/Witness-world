// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.20;

/// @notice Undeployed interface sketch (TRION Part 15.4).
/// @dev This interface is documentation/procurement surface only. It is not
/// deployed, has not been compiled with solc on this machine, and must not
/// be treated as a live oracle integration. The canonical 256-byte signal
/// encoding is produced off-chain; this struct mirrors §8.4/§5 of the
/// Witness World build prompt for future integrators.
interface ITRIONConsumer {
    struct TRIONSignal {
        bytes32 signalId;
        uint8 signalType; // 0=VALUATION, 1=SILENCE, ... (19 types)
        bytes32 entityId;
        int256 signalValue; // absent/reverted on SILENCE by consumer logic
        int256 ci95Low;
        int256 ci95High;
        int256 coherence;
        int256 threshold;
        bytes provenanceRoot;
        bytes64 genomicSignature;
        uint32 securityGeneration;
        uint32 validatorCount;
        uint64 timestamp;
        uint64 ttl;
    }

    function consumeSignal(TRIONSignal calldata signal) external;
}
