// workerd harness: exposes the crypto lib over local HTTP so the Node test driver
// can probe support, check vectors and generate workerd-sealed vectors.
// Bodies are never logged.
import { type Backends, type Suite, type Vectors, checkVectors, makeSealVector, probeSupport } from '../src/index.ts';

export default {
  async fetch(req: Request): Promise<Response> {
    const path = new URL(req.url).pathname;
    try {
      if (path === '/probe') return Response.json(await probeSupport());
      if (path === '/check' && req.method === 'POST') {
        const { vectors, backends } = (await req.json()) as { vectors: Vectors; backends?: Backends };
        return Response.json(await checkVectors(vectors, backends));
      }
      if (path === '/seal' && req.method === 'POST') {
        const { suite, purpose, plaintext, backends } = (await req.json()) as { suite: Suite; purpose: string; plaintext: string; backends?: Backends };
        const used = {};
        const v = await makeSealVector(suite, purpose, plaintext, 'workerd', backends, used);
        return Response.json({ vector: v, used });
      }
      return new Response('not found', { status: 404 });
    } catch (e) {
      return Response.json({ error: (e as Error).message }, { status: 500 });
    }
  },
};
