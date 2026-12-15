// SDK example: getSignal -> verifySignal -> subscribe (5s).
// Run against a running local server:
//   node --experimental-strip-types scripts/sdk-example.mjs
// Override the server with WITNESS_WORLD_BASE_URL (default http://127.0.0.1:8000).
import { createWitnessWorldClient } from "../sdk/typescript/src/client.ts";

const baseUrl = process.env.WITNESS_WORLD_BASE_URL || "http://127.0.0.1:8000";
const client = createWitnessWorldClient({ baseUrl });

const health = await client.health();
console.log("health:", health.status, health.database);

const directory = await client.beoDirectory({ limit: 5 });
if (!directory.length) {
  console.log("No public BEOs available for getSignal; example exiting cleanly.");
  process.exit(0);
}
const beoId = directory[0].beo_id;

const signal = await client.getSignal(beoId);
console.log("getSignal:", beoId, "type=", signal.signal_type, "candidate_only=", signal.candidate_only);

const verification = await client.verifySignal(signal);
console.log("verifySignal:", JSON.stringify(verification));

const subscribed = [];
const unsubscribe = client.subscribe(
  beoId,
  (candidate) => {
    subscribed.push(candidate.signal_type);
    console.log("subscribe received:", candidate.signal_type);
  },
  { types: ["VALUATION", "SILENCE"], intervalMs: 1000 }
);
await new Promise((resolve) => setTimeout(resolve, 5000));
unsubscribe();
console.log(`subscribe finished after 5s (${subscribed.length} update(s))`);
