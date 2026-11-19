import { test as teardown } from "@playwright/test";
import { resetConversation, savedToken } from "./support";

// Runs after every journey: the next run (or an exploration tester) finds the
// shared account's conversation empty, whatever a journey left in it.
teardown("reset the shared account's conversation", async ({ request }) => {
  await resetConversation(request, savedToken("e2e/.auth/state.json"));
});
