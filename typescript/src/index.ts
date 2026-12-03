// Must stay the first import: it records when SDK import began.
import { markImportFinished } from "./startup.js";

// Main Render SDK class

export * from "./errors.js";
// Experimental features - types only (instances accessed via render.experimental)
export type { ExperimentalClient } from "./experimental/index.js";
export { Render } from "./render.js";
export {
  type Sandbox,
  type SandboxBuild,
  type SandboxBuildCreateInput,
  type SandboxBuildGetInput,
  type SandboxBuildSource,
  type SandboxBuildStatus,
  SandboxBuildsClient,
  type SandboxCopyFromOptions,
  type SandboxCopyFromResult,
  type SandboxCopyToOptions,
  type SandboxCreateInput,
  type SandboxCredential,
  type SandboxCredentialCreateInput,
  type SandboxCredentialDeleteInput,
  type SandboxCredentialGetInput,
  type SandboxCredentialInjection,
  type SandboxCredentialListInput,
  type SandboxCredentialRestoreInput,
  SandboxCredentialsClient,
  type SandboxCredentialUpdateInput,
  type SandboxCredentialVersion,
  type SandboxDownload,
  type SandboxDownloadOptions,
  type SandboxEgressRule,
  type SandboxExecEvent,
  type SandboxExecPromise,
  type SandboxExecResult,
  SandboxExecStreamError,
  type SandboxExecution,
  type SandboxExposedPort,
  SandboxesClient,
  type SandboxGroup,
  type SandboxGroupListInput,
  type SandboxGroupWithCursor,
  type SandboxImage,
  type SandboxImageGetInput,
  type SandboxImageImportInput,
  type SandboxImageListInput,
  type SandboxImageSource,
  type SandboxImageStatus,
  SandboxImagesClient,
  type SandboxImageWithCursor,
  type SandboxNetworkPolicy,
  type SandboxPlan,
  type SandboxPortInput,
  type SandboxPortListInput,
  SandboxPortsClient,
  type SandboxRegistryCredential,
  type SandboxRegistryCredentials,
  type SandboxSharedFilesystem,
  type SandboxSnapshot,
  type SandboxSnapshotCreateInput,
  type SandboxSnapshotDeleteInput,
  type SandboxSnapshotGetInput,
  type SandboxSnapshotKind,
  type SandboxSnapshotListInput,
  type SandboxSnapshotStatus,
  SandboxSnapshotsClient,
  type SandboxSnapshotWithCursor,
  type SandboxUploadContentType,
  type SandboxUploadData,
  type SandboxUploadOptions,
  type SandboxWaitOptions,
} from "./sandboxes/index.js";
export {
  type SharedFilesystem,
  type SharedFilesystemCreateInput,
  type SharedFilesystemListInput,
  SharedFilesystemsClient,
} from "./sharedFilesystems/index.js";
export { getUserAgent, VERSION } from "./version.js";

markImportFinished();
