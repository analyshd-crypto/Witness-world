import type { SignalType, TrionSignal } from "../src/signals.js";
import type { SpectralAnalysis, WitnessWorldClient } from "../src/client.js";

declare const silence: TrionSignal<"SILENCE">;

// @ts-expect-error SILENCE must never be accepted as a VALUATION.
const invalidValuation: TrionSignal<"VALUATION"> = silence;
void invalidValuation;

function exhaustSignal(signal: TrionSignal): SignalType {
  switch (signal.signal_type) {
    case "VALUATION":
    case "SILENCE":
    case "MANIPULATION_ALERT":
    case "GENESIS":
    case "RESURRECTION":
    case "FORK_DIVERGENCE":
    case "TRAJECTORY":
    case "NEGATIVE_SPACE":
    case "PHASE_TRANSITION":
    case "SYSTEMIC_RISK":
    case "LIQUIDITY_HEALTH":
    case "GOVERNANCE_SIGNAL":
    case "CROSS_CHAIN_COHERENCE":
    case "STABLECOIN_HEALTH":
    case "MEV_EXPOSURE":
    case "INSTITUTIONAL_BEHAVIORAL":
    case "REGULATORY_BEHAVIORAL":
    case "ECOSYSTEM_HEALTH":
    case "BOOTSTRAP":
      return signal.signal_type;
    default: {
      const impossible: never = signal;
      return impossible;
    }
  }
}

void exhaustSignal;

declare const client: WitnessWorldClient;
const frameResult: Promise<SpectralAnalysis> = client.analyzeSensorFrame({ sample_rate_hz: 128, samples: [0, 1, 0, -1] });
void frameResult;
