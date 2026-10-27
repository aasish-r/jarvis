import api from "./client";

/** A scalar a list route can carry in its query string. */
export type ResourceParam = string | number | boolean | undefined;

/** Options for a collection resource's `list` call. */
export interface ResourceListOptions {
  params?: Record<string, ResourceParam>;
}

/** How a resource's routes differ from the owned-resource defaults. */
export interface ResourceOptions {
  /**
   * Verb for `update`. PATCH is the owned-resource default because most
   * updates are partial; PUT is for routes that replace the record.
   */
  updateMethod?: "patch" | "put";
}

/** Options for a resource with exactly one row per owner. */
export interface SingletonResourceOptions extends ResourceOptions {
  singleton: true;
}

/** A collection resource's five standard routes. */
export interface Resource<TResponse, TCreate, TUpdate> {
  list(options?: ResourceListOptions): Promise<TResponse[]>;
  get(id: string): Promise<TResponse>;
  create(data: TCreate): Promise<TResponse>;
  update(id: string, data: TUpdate): Promise<TResponse>;
  remove(id: string): Promise<void>;
}

/** A singleton's read and update; its URL carries no id. */
export interface SingletonResource<TResponse, TUpdate> {
  get(): Promise<TResponse>;
  update(data: TUpdate): Promise<TResponse>;
}

/**
 * Bind one owned resource to the client's path, verb, and unwrap conventions.
 *
 * This is the client half of `owned_resource_router` (ADR-0021). A domain
 * module declares which resource it owns and keeps only the routes that differ
 * (goal progress, the guideline delete-is-archive comment, …) instead of
 * restating `api.get(...); return res.data` per call. Requests are awaited so
 * failures reject, but nothing here settles effects: the axios interceptor
 * still owns cache invalidation (see `client.ts`).
 *
 * A singleton (`{ singleton: true }`) is addressed at `path` itself — one row
 * per owner, so an id would be invented and list/create/delete do not exist.
 */
// A singleton has no create payload; `TCreate` stays in the signature so
// callers name `TUpdate` through the same three type parameters.
// eslint-disable-next-line @typescript-eslint/no-unused-vars
export function defineResource<TResponse, TCreate = unknown, TUpdate = unknown>(
  path: string,
  opts: SingletonResourceOptions,
): SingletonResource<TResponse, TUpdate>;
export function defineResource<TResponse, TCreate = unknown, TUpdate = unknown>(
  path: string,
  opts?: ResourceOptions,
): Resource<TResponse, TCreate, TUpdate>;
export function defineResource<TResponse, TCreate = unknown, TUpdate = unknown>(
  path: string,
  opts: ResourceOptions & { singleton?: boolean } = {},
):
  | Resource<TResponse, TCreate, TUpdate>
  | SingletonResource<TResponse, TUpdate> {
  const updateMethod = opts.updateMethod ?? "patch";

  const read = async (url: string): Promise<TResponse> => {
    const res = await api.get<TResponse>(url);
    return res.data;
  };

  const sendUpdate = async (url: string, data: TUpdate): Promise<TResponse> => {
    const res =
      updateMethod === "put"
        ? await api.put<TResponse>(url, data)
        : await api.patch<TResponse>(url, data);
    return res.data;
  };

  if (opts.singleton) {
    const singleton: SingletonResource<TResponse, TUpdate> = {
      get: () => read(path),
      update: (data) => sendUpdate(path, data),
    };
    return singleton;
  }

  const member = (id: string) => `${path}/${id}`;
  const resource: Resource<TResponse, TCreate, TUpdate> = {
    async list(options) {
      const res = await api.get<TResponse[]>(path, options);
      return res.data;
    },
    get: (id) => read(member(id)),
    async create(data) {
      const res = await api.post<TResponse>(path, data);
      return res.data;
    },
    update: (id, data) => sendUpdate(member(id), data),
    async remove(id) {
      await api.delete(member(id));
    },
  };
  return resource;
}
