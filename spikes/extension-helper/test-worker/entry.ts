// Re-exports the T2 spike Worker unchanged, except the vault's outgoing fetch answers Anthropic locally.
import worker from "../../worker/src/index";
import { UserVault as Base } from "../../worker/src/vault";

export class UserVault extends Base {
  constructor(ctx: DurableObjectState, env: ConstructorParameters<typeof Base>[1]) {
    super(ctx, env);
    this.fetchImpl = async (input, init) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (url === "https://api.anthropic.com/v1/messages")
        return Response.json({ id: "msg_t7", type: "message", role: "assistant", content: [{ type: "text", text: "Focus on the repayment first." }] });
      return new Response("unexpected-outbound", { status: 599 });
    };
  }
}
export default worker;
