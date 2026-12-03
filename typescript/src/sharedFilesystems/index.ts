import type { Client } from "openapi-fetch";

import { RenderError } from "../errors.js";
import type { components, paths } from "../generated/schema.js";
import { getApiError } from "../utils/http.js";

/**
 * A named filesystem shared by workloads in a workspace. It lives in one region, and only
 * workloads in that region can mount it.
 */
export type SharedFilesystem = components["schemas"]["sharedFilesystem"];

/** Options for listing shared filesystems. */
export type SharedFilesystemListInput = {
  /** Defaults to the client's owner ID. */
  ownerId?: `tea-${string}`;
};

/** Options for creating shared filesystems */
export type SharedFilesystemCreateInput = {
  name: string;
  /** Defaults to the client's owner ID. */
  ownerId?: `tea-${string}`;
};

/**
 * Manages shared filesystems.
 *
 * A filesystem can be created explicitly through this client, or they are
 * created automatically the first time a sandbox mounts one (see the
 * `sharedFilesystems` parameter on `SandboxCreateInput`).
 *
 * Shared filesystems are currently in alpha and the API is subject to change.
 */
export class SharedFilesystemsClient {
  constructor(
    private readonly apiClient: Client<paths>,
    private readonly defaultOwnerId?: string,
  ) {}

  /**
   * Lists the shared filesystems in the workspace.
   *
   * @throws RenderError if no `ownerId` is given and the client has no default owner.
   */
  async list({ ownerId }: SharedFilesystemListInput = {}): Promise<SharedFilesystem[]> {
    const owner = this.resolveOwnerId(ownerId);
    const { data, error, response } = await this.apiClient.GET("/shared-filesystems", {
      params: { query: { ownerId: owner } },
    });
    if (error !== undefined || !response.ok || data === undefined) {
      throw apiError(error, response, `Failed to list shared filesystems in workspace ${owner}`);
    }
    return data;
  }

  /**
   *
   * @param param0 Creates a shared filesystem with the given name
   *
   * This call is idempotent, so subsequent creates with the same name will
   * return the existing filesystem with that name
   *
   * @throws RenderError if no `ownerId` is given and the client has no default owner.
   */
  async create({ name, ownerId }: SharedFilesystemCreateInput): Promise<SharedFilesystem> {
    const owner = this.resolveOwnerId(ownerId);
    const { data, error, response } = await this.apiClient.POST("/shared-filesystems", {
      body: { ownerId: owner, name },
    });
    if (error !== undefined || !response.ok || data === undefined) {
      throw apiError(error, response, `Failed to create shared filesystem in workspace ${owner}`);
    }
    return data;
  }

  private resolveOwnerId(ownerId: string | undefined): string {
    const owner = ownerId || this.defaultOwnerId;
    if (!owner) {
      throw new RenderError(
        "ownerId is required. Provide it as a parameter or set the RENDER_WORKSPACE_ID environment variable.",
      );
    }
    return owner;
  }
}

function apiError(error: unknown, response: Response, context: string): Error {
  const body = error as { message?: unknown; code?: unknown } | null | undefined;
  const message = typeof body?.message === "string" ? body.message : response.statusText;
  const code = typeof body?.code === "string" ? body.code : undefined;
  return getApiError(message, response, context, code);
}
