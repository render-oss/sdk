import type { Client } from "openapi-fetch";
import { ClientError, RenderError } from "../errors.js";
import type { paths } from "../generated/schema.js";
import { type SharedFilesystem, SharedFilesystemsClient } from "./index.js";

const FILESYSTEM: SharedFilesystem = {
  id: "sfs-cph1rs3idesc73a2b2mg",
  ownerId: "tea-test",
  name: "data",
  region: "oregon",
  createdAt: "2026-10-22T18:30:00Z",
};

function mockGet(result: { status: number; data?: unknown; error?: unknown }): Client<paths> {
  return {
    GET: vi.fn().mockResolvedValue({
      data: result.data,
      error: result.error,
      response: new Response(null, { status: result.status }),
    }),
  } as unknown as Client<paths>;
}

describe("SharedFilesystemsClient", () => {
  describe("list", () => {
    it("lists shared filesystems for the requested owner", async () => {
      const apiClient = mockGet({ status: 200, data: [FILESYSTEM] });
      const client = new SharedFilesystemsClient(apiClient, "tea-default");

      await expect(client.list({ ownerId: "tea-test" })).resolves.toEqual([FILESYSTEM]);
      expect(apiClient.GET).toHaveBeenCalledWith("/shared-filesystems", {
        params: { query: { ownerId: "tea-test" } },
      });
    });

    it("uses the client default owner when called without options", async () => {
      const apiClient = mockGet({ status: 200, data: [] });
      const client = new SharedFilesystemsClient(apiClient, "tea-default");

      await expect(client.list()).resolves.toEqual([]);
      expect(apiClient.GET).toHaveBeenCalledWith("/shared-filesystems", {
        params: { query: { ownerId: "tea-default" } },
      });
    });

    it("requires an owner", async () => {
      const apiClient = mockGet({ status: 200, data: [] });
      const client = new SharedFilesystemsClient(apiClient);

      await expect(client.list()).rejects.toThrow(RenderError);
      expect(apiClient.GET).not.toHaveBeenCalled();
    });

    it("names the workspace in API errors", async () => {
      const apiClient = mockGet({ status: 404, error: { message: "not found" } });
      const client = new SharedFilesystemsClient(apiClient, "tea-default");

      const err = await client.list().catch((e: unknown) => e);
      expect(err).toBeInstanceOf(ClientError);
      expect((err as Error).message).toContain(
        "Failed to list shared filesystems in workspace tea-default",
      );
    });
  });
});
