import { test as teardown } from "@playwright/test";
import { STATE_FILE, resetConversation, savedToken } from "./support";

// Runs after every journey: the next run (or an exploration tester) finds the
// shared account's conversation empty, whatever a journey left in it.
teardown("reset the shared account's conversation", async ({ request }) => {
  await resetConversation(request, savedToken(STATE_FILE));
});
