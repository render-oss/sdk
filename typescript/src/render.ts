import type { Client } from "openapi-fetch";
import { RenderError } from "./errors.js";
import { ExperimentalClient } from "./experimental/experimental.js";
import type { paths } from "./generated/schema.js";
import { SandboxesClient } from "./sandboxes/index.js";
import { SharedFilesystemsClient } from "./sharedFilesystems/index.js";
import { createApiClient } from "./utils/create-api-client.js";
import { getBaseUrl } from "./utils/get-base-url.js";
import { isLocalDev } from "./utils/is-local-dev.js";
import { WorkflowsClient } from "./workflows/client/index.js";
import type { ClientOptions } from "./workflows/client/types.js";

/**
 * Main Render SDK class providing access to all Render products
 */
export class Render {
  public readonly workflows: WorkflowsClient;
  public readonly sandboxes: SandboxesClient;
  /**
   * Manages shared filesystems. Shared filesystems are currently in alpha and the API is subject
   * to change.
   */
  public readonly sharedFilesystems: SharedFilesystemsClient;
  public readonly experimental: ExperimentalClient;

  private readonly apiClient: Client<paths>;

  /**
   * Create a new Render SDK instance
   * @param options Client configuration options
   */
  constructor(options?: ClientOptions) {
    const token = options?.token || process.env.RENDER_API_KEY || "";
    const baseUrl = getBaseUrl(options);
    if (!token && !isLocalDev(options)) {
      throw new RenderError(
        "API token is required. Provide it via options.token or RENDER_API_KEY environment variable.",
      );
    }
    this.apiClient = createApiClient(baseUrl, token);
    this.workflows = new WorkflowsClient(this.apiClient, baseUrl, token);

    const defaultOwnerId = options?.ownerId || process.env.RENDER_WORKSPACE_ID || undefined;
    const defaultRegion = options?.region || process.env.RENDER_REGION || undefined;
    this.sandboxes = new SandboxesClient(this.apiClient, defaultOwnerId, defaultRegion);
    this.sharedFilesystems = new SharedFilesystemsClient(this.apiClient, defaultOwnerId);
    this.experimental = new ExperimentalClient(this.apiClient, defaultOwnerId, defaultRegion);
  }
}
