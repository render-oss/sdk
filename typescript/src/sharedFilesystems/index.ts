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

/**
 * Manages shared filesystems. A filesystem is created the first time a sandbox mounts its name;
 * see `sharedFilesystems` on `SandboxCreateInput`.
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
    const owner = ownerId || this.defaultOwnerId;
    if (!owner) {
      throw new RenderError(
        "ownerId is required. Provide it as a parameter or set the RENDER_WORKSPACE_ID environment variable.",
      );
    }
    const { data, error, response } = await this.apiClient.GET("/shared-filesystems", {
      params: { query: { ownerId: owner } },
    });
    if (error !== undefined || !response.ok || data === undefined) {
      const body = error as { message?: unknown; code?: unknown } | null | undefined;
      const message = typeof body?.message === "string" ? body.message : response.statusText;
      const code = typeof body?.code === "string" ? body.code : undefined;
      throw getApiError(
        message,
        response,
        `Failed to list shared filesystems in workspace ${owner}`,
        code,
      );
    }
    return data;
  }
}
