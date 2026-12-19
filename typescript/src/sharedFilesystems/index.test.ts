import type { Client } from "openapi-fetch";
import {
  ClientError,
  RenderError,
  SharedFilesystemInUseError,
  SharedFilesystemNotFoundError,
} from "../errors.js";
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

function mockPost(result: { status: number; data?: unknown; error?: unknown }): Client<paths> {
  return {
    POST: vi.fn().mockResolvedValue({
      data: result.data,
      error: result.error,
      response: new Response(null, { status: result.status }),
    }),
  } as unknown as Client<paths>;
}

function mockDelete(result: { status: number; error?: unknown }): Client<paths> {
  return {
    DELETE: vi.fn().mockResolvedValue({
      data: undefined,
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

  describe("create", () => {
    it.each([201, 200])("returns the filesystem on a %i response", async (status) => {
      const apiClient = mockPost({ status, data: FILESYSTEM });
      const client = new SharedFilesystemsClient(apiClient, "tea-default");

      await expect(client.create({ name: "data", ownerId: "tea-test" })).resolves.toEqual(
        FILESYSTEM,
      );
      expect(apiClient.POST).toHaveBeenCalledWith("/shared-filesystems", {
        body: { ownerId: "tea-test", name: "data" },
      });
    });

    it("uses the client default owner", async () => {
      const apiClient = mockPost({ status: 201, data: FILESYSTEM });
      const client = new SharedFilesystemsClient(apiClient, "tea-default");

      await client.create({ name: "data" });
      expect(apiClient.POST).toHaveBeenCalledWith("/shared-filesystems", {
        body: { ownerId: "tea-default", name: "data" },
      });
    });

    it("requires an owner", async () => {
      const apiClient = mockPost({ status: 201, data: FILESYSTEM });
      const client = new SharedFilesystemsClient(apiClient);

      await expect(client.create({ name: "data" })).rejects.toThrow(RenderError);
      expect(apiClient.POST).not.toHaveBeenCalled();
    });

    it("throws a ClientError with status 409 for a name in another region", async () => {
      const apiClient = mockPost({
        status: 409,
        error: { message: "shared filesystem exists in a different region" },
      });
      const client = new SharedFilesystemsClient(apiClient, "tea-default");

      const err = await client.create({ name: "data" }).catch((e: unknown) => e);
      expect(err).toBeInstanceOf(ClientError);
      expect((err as ClientError).statusCode).toBe(409);
      expect((err as Error).message).toContain(
        "Failed to create shared filesystem in workspace tea-default",
      );
    });
  });

  describe("delete", () => {
    it("deletes the filesystem by ID", async () => {
      const apiClient = mockDelete({ status: 204 });
      const client = new SharedFilesystemsClient(apiClient);

      await expect(client.delete({ sharedFilesystemId: FILESYSTEM.id })).resolves.toBeUndefined();
      expect(apiClient.DELETE).toHaveBeenCalledWith("/shared-filesystems/{sharedFilesystemId}", {
        params: { path: { sharedFilesystemId: FILESYSTEM.id } },
      });
    });

    it.each([
      {
        status: 409,
        error: {
          code: "shared_filesystem_in_use",
          message: "shared filesystem is mounted by a sandbox that has not ended",
        },
        ErrorClass: SharedFilesystemInUseError,
      },
      {
        status: 404,
        error: { message: "shared filesystem not found" },
        ErrorClass: SharedFilesystemNotFoundError,
      },
    ])("throws $ErrorClass.name for a $status", async ({ status, error, ErrorClass }) => {
      const apiClient = mockDelete({ status, error });
      const client = new SharedFilesystemsClient(apiClient);

      const err = await client
        .delete({ sharedFilesystemId: FILESYSTEM.id })
        .catch((e: unknown) => e);
      expect(err).toBeInstanceOf(ErrorClass);
      expect((err as ClientError).statusCode).toBe(status);
      expect((err as Error).message).toContain(
        `Failed to delete shared filesystem ${FILESYSTEM.id}`,
      );
    });

    it("throws a plain ClientError for a 409 with another code", async () => {
      const apiClient = mockDelete({ status: 409, error: { code: "other", message: "no" } });
      const client = new SharedFilesystemsClient(apiClient);

      const err = await client
        .delete({ sharedFilesystemId: FILESYSTEM.id })
        .catch((e: unknown) => e);
      expect(err).toBeInstanceOf(ClientError);
      expect(err).not.toBeInstanceOf(SharedFilesystemInUseError);
    });
  });
});
