// biome-ignore-all lint/correctness/noUnusedVariables: type-only tests; symbols are referenced for type checking
import type { Readable } from "node:stream";
import {
  type DeleteObjectInput,
  type GetObjectInput,
  ObjectApi,
  type ObjectClient,
  type ObjectData,
  type ObjectIdentifier,
  type ObjectScope,
  type PresignedDownloadUrl,
  type PresignedUploadUrl,
  type PutObjectInput,
  type PutObjectInputBuffer,
  type PutObjectInputStream,
  type PutObjectResult,
  type Region,
  type ScopedDeleteObjectInput,
  type ScopedGetObjectInput,
  type ScopedObjectClient,
  type ScopedPutObjectInput,
} from "../experimental/index.js";
import type { ExperimentalClient } from "../index.js";
import {
  AbortError,
  ClientError,
  getUserAgent,
  Render,
  RenderError,
  type Sandbox,
  ServerError,
  TaskRunError,
  TimeoutError,
  VERSION,
} from "../index.js";
import {
  type CallbackRequest,
  type ClientOptions,
  createWorkflowsClient,
  type FlowContext,
  type FlowData,
  type FlowRun,
  type FlowRunDetails,
  type FlowRunMetadata,
  FlowRunStatus,
  type FlowRunWithCursor,
  type FlowSlug,
  type GetInputResponse,
  type GetSubtaskResultRequest,
  type GetSubtaskResultResponse,
  type ListFlowRunsParams,
  type ListTaskRunsParams,
  type RegisterTaskOptions,
  type RegisterTasksRequest,
  type Retry,
  type RunFlowRequest,
  type RunSubtaskRequest,
  type RunSubtaskResponse,
  type RunTaskRequest,
  run,
  type StartFlowOptions,
  startTaskServer,
  type TaskContext,
  type TaskData,
  type TaskDefinition,
  TaskEventType,
  TaskExecutor,
  type TaskFunction,
  type TaskInput,
  type TaskMetadata,
  type TaskOptions,
  TaskRegistry,
  type TaskRun,
  type TaskRunDetails,
  type TaskRunMetadata,
  TaskRunResult,
  TaskRunStatus,
  type TaskRunWithCursor,
  type TaskSlug,
  task,
  type WorkflowsClient,
  WorkflowTaskContext,
} from "./index.js";

describe("Exported symbols", () => {
  it("ObjectApi is a constructor", () => {
    expect(typeof ObjectApi).toBe("function");
  });

  it("createWorkflowsClient returns WorkflowsClient", () => {
    expectTypeOf(createWorkflowsClient).toBeFunction();
    expectTypeOf(createWorkflowsClient).parameter(0).toExtend<ClientOptions | undefined>();
    expectTypeOf(createWorkflowsClient).returns.toExtend<WorkflowsClient>();
  });

  it("run is an async function accepting socket path", () => {
    expectTypeOf(run).toBeFunction();
    expectTypeOf(run).parameter(0).toEqualTypeOf<string>();
    expectTypeOf(run).returns.toExtend<Promise<void>>();
  });

  it("startTaskServer is an async function", () => {
    expectTypeOf(startTaskServer).toBeFunction();
    expectTypeOf(startTaskServer).returns.toExtend<Promise<void>>();
  });

  it("TaskExecutor is a constructor", () => {
    expect(typeof TaskExecutor).toBe("function");
    expectTypeOf<InstanceType<typeof TaskExecutor>>().toHaveProperty("executeTask");
  });

  it("TaskRunResult is a constructor with taskRunId and get()", () => {
    expect(typeof TaskRunResult).toBe("function");
    expectTypeOf<InstanceType<typeof TaskRunResult>>().toHaveProperty("get");
    expectTypeOf<InstanceType<typeof TaskRunResult>>().toHaveProperty("taskRunId");
  });

  it("TaskRunStatus covers every status the API returns", () => {
    expectTypeOf<`${TaskRunStatus}`>().toEqualTypeOf<TaskRun["status"]>();
  });

  it("FlowRunStatus covers every status the API returns", () => {
    expectTypeOf<`${FlowRunStatus}`>().toEqualTypeOf<FlowRun["status"]>();
  });

  it("WorkflowsClient exposes flow run methods", () => {
    expectTypeOf<WorkflowsClient["startFlow"]>().returns.toExtend<Promise<FlowRun>>();
    expectTypeOf<WorkflowsClient["getFlowRun"]>().returns.toExtend<Promise<FlowRunDetails>>();
    expectTypeOf<WorkflowsClient["cancelFlowRun"]>().parameter(0).toEqualTypeOf<string>();
    expectTypeOf<WorkflowsClient["listFlowRuns"]>().returns.toExtend<
      Promise<FlowRunWithCursor[]>
    >();
  });

  it("TaskEventType maps to SSE event name strings", () => {
    expect(TaskEventType.COMPLETED).toBe("task.completed");
    expect(TaskEventType.SUCCEEDED).toBe("task.succeeded");
    expect(TaskEventType.FAILED).toBe("task.failed");
    expect(TaskEventType.CANCELED).toBe("task.canceled");
  });

  it("WorkflowsClient exposes startTask and streaming helpers", () => {
    expectTypeOf<WorkflowsClient["startTask"]>().returns.toExtend<Promise<TaskRunResult>>();
    expectTypeOf<WorkflowsClient["cancelTaskRun"]>().parameter(0).toEqualTypeOf<string>();
    expectTypeOf<WorkflowsClient["taskRunEvents"]>().parameter(0).toEqualTypeOf<string[]>();
  });
});

describe("TaskFunction type", () => {
  it("takes a context first, then typed args", () => {
    expectTypeOf<TaskFunction<[string, number], boolean>>().toExtend<
      (ctx: TaskContext, a: string, b: number) => boolean | Promise<boolean>
    >();
  });

  it("allows async return type", () => {
    const asyncFn: TaskFunction<[string], number> = async (_ctx, s) => s.length;
    expectTypeOf(asyncFn).returns.toExtend<number | Promise<number>>();
  });

  it("allows sync return type", () => {
    const syncFn: TaskFunction<[string], number> = (_ctx, s) => s.length;
    expectTypeOf(syncFn).returns.toExtend<number | Promise<number>>();
  });
});

describe("TaskDefinition type", () => {
  it("exposes the registered name and function", () => {
    expectTypeOf<TaskDefinition<[string], number>>().toHaveProperty("name");
    expectTypeOf<TaskDefinition<[string], number>["name"]>().toEqualTypeOf<string>();
    expectTypeOf<TaskDefinition<[string], number>["func"]>().toEqualTypeOf<
      TaskFunction<[string], number>
    >();
  });

  it("is not itself callable", () => {
    expectTypeOf<TaskDefinition<[string], number>>().not.toExtend<(...args: never[]) => unknown>();
  });
});

describe("FlowContext type", () => {
  it("exposes readonly run metadata", () => {
    expectTypeOf<FlowContext["metadata"]>().toEqualTypeOf<FlowRunMetadata>();
    expectTypeOf<FlowRunMetadata>().toEqualTypeOf<{
      readonly flowRunId: string;
      readonly rootFlowRunId: string;
      readonly parentFlowRunId?: string;
    }>();
  });
});

describe("TaskContext type", () => {
  it("has metadata and a run method", () => {
    expectTypeOf<TaskContext>().toHaveProperty("metadata");
    expectTypeOf<TaskContext>().toHaveProperty("run");
  });

  it("exposes readonly execution metadata", () => {
    expectTypeOf<TaskContext["metadata"]>().toEqualTypeOf<TaskRunMetadata>();
    expectTypeOf<TaskRunMetadata["taskRunId"]>().toEqualTypeOf<string | undefined>();
    expectTypeOf<TaskRunMetadata["rootTaskRunId"]>().toEqualTypeOf<string | undefined>();
    expectTypeOf<TaskRunMetadata["parentTaskRunId"]>().toEqualTypeOf<string | undefined>();
  });

  it("run is generic over the task definition", () => {
    // The precise argument and return types are checked in testTaskContext below,
    // which type checks without executing.
    expectTypeOf<TaskContext["run"]>().toBeFunction();
  });

  it("WorkflowTaskContext implements TaskContext", () => {
    expect(typeof WorkflowTaskContext).toBe("function");
    expectTypeOf<InstanceType<typeof WorkflowTaskContext>>().toExtend<TaskContext>();
  });
});

async function testRenderClient() {
  const render = new Render({
    baseUrl: "https://api.render.com",
    token: "test-token",
    useLocalDev: false,
    localDevUrl: "http://localhost:8080",
  });

  const renderDefault = new Render();

  const workflows: WorkflowsClient = render.workflows;
  const experimental: ExperimentalClient = render.experimental;
  const objects: ObjectClient = render.experimental.storage.objects;
}

// Callers annotate sandboxes they keep, e.g. a pool of warm sandboxes.
async function testSandboxType() {
  const render = new Render({ token: "test" });

  const created: Sandbox = await render.sandboxes.create();
  const fetched: Sandbox = await render.sandboxes.get(created.id);
}

async function testWorkflowsClient() {
  const render = new Render({ token: "test" });

  const taskResult: TaskRunDetails = await render.workflows.runTask("workflow-slug/task-name", [
    "arg1",
    "arg2",
    { key: "value" },
  ]);

  const id: string = taskResult.id;
  const taskId: string = taskResult.taskId;
  const status: TaskRunDetails["status"] = taskResult.status;
  const results: unknown = taskResult.results;
  const error: string | undefined = taskResult.error;
  const startedAt: string | undefined = taskResult.startedAt;
  const completedAt: string | undefined = taskResult.completedAt;
  const input: unknown[] | { [key: string]: unknown } = taskResult.input;
  const parentTaskRunId: string = taskResult.parentTaskRunId;
  const rootTaskRunId: string = taskResult.rootTaskRunId;
  const retries: number = taskResult.retries;

  const controller = new AbortController();
  const taskResultWithSignal: TaskRunDetails = await render.workflows.runTask(
    "my-workflow/greet",
    ["World"],
    controller.signal,
  );

  const taskRunDetails: TaskRunDetails = await render.workflows.getTaskRun("task-run-id-123");

  const taskRuns: TaskRunWithCursor[] = await render.workflows.listTaskRuns({
    cursor: "cursor-123",
    limit: 50,
    taskSlug: ["tsk-1234", "my-workflow/my-task"],
    rootTaskRunId: ["root-task-run-id"],
    ownerId: ["owner-123"],
    workflowVersionId: ["version-123"],
    workflowId: ["workflow-123"],
  });

  if (taskRuns.length > 0) {
    const run = taskRuns[0].taskRun;
    const runId: string = run.id;
    const runTaskId: string = run.taskId;
    const runStatus: TaskRun["status"] = run.status;
    const runStartedAt: string | undefined = run.startedAt;
    const runCompletedAt: string | undefined = run.completedAt;
    const runParentTaskRunId: string = run.parentTaskRunId;
    const runRootTaskRunId: string = run.rootTaskRunId;
    const runRetries: number = run.retries;
  }
}

async function testFlowsClient() {
  const render = new Render({ token: "test" });

  const slug: FlowSlug = "workflow-slug/flow-name:v1";
  const positional: FlowData = ["arg1", 2];
  const named: FlowData = { key: "value" };
  const request: RunFlowRequest = { flow: slug, input: named, idempotencyKey: "key-1" };
  const options: StartFlowOptions = { signal: new AbortController().signal, idempotencyKey: "k" };

  const started: FlowRun = await render.workflows.startFlow(slug, positional, options);
  const startedId: string = started.id;
  const startedWithSignal: FlowRun = await render.workflows.startFlow(
    slug,
    named,
    new AbortController().signal,
  );

  const flowResult: FlowRunDetails = await render.workflows.getFlowRun("frn-123");
  const id: string = flowResult.id;
  const flowId: string = flowResult.flowId;
  const status: FlowRunDetails["status"] = flowResult.status;
  const results: unknown[] = flowResult.results;
  const error: string | undefined = flowResult.error;
  const input: unknown[] | { [key: string]: unknown } = flowResult.input;
  const attempt: number = flowResult.attempts[0].attempt;

  await render.workflows.cancelFlowRun("frn-123");

  const params: ListFlowRunsParams = {
    cursor: "cursor-123",
    limit: 50,
    flowSlug: ["my-workflow/my-flow"],
    flowId: ["flw-123"],
    status: [FlowRunStatus.RUNNING, "paused"],
    ownerId: ["owner-123"],
    workflowVersionId: ["version-123"],
    workflowId: ["workflow-123"],
  };
  const flowRuns: FlowRunWithCursor[] = await render.workflows.listFlowRuns(params);
  if (flowRuns.length > 0) {
    const run: FlowRun = flowRuns[0].flowRun;
    const cursor: string = flowRuns[0].cursor;
  }
}

function testFlowRunStatus() {
  const pending: "pending" = FlowRunStatus.PENDING;
  const running: "running" = FlowRunStatus.RUNNING;
  const paused: "paused" = FlowRunStatus.PAUSED;
  const suspended: "suspended" = FlowRunStatus.SUSPENDED;
  const sleeping: "sleeping" = FlowRunStatus.SLEEPING;
  const succeeded: "succeeded" = FlowRunStatus.SUCCEEDED;
  const failed: "failed" = FlowRunStatus.FAILED;
  const canceled: "canceled" = FlowRunStatus.CANCELED;
}

function testTaskRunStatus() {
  const pending: TaskRunStatus = TaskRunStatus.PENDING;
  const running: TaskRunStatus = TaskRunStatus.RUNNING;
  const paused: TaskRunStatus = TaskRunStatus.PAUSED;
  const suspended: TaskRunStatus = TaskRunStatus.SUSPENDED;
  const sleeping: TaskRunStatus = TaskRunStatus.SLEEPING;
  const completed: TaskRunStatus = TaskRunStatus.COMPLETED;
  const succeeded: TaskRunStatus = TaskRunStatus.SUCCEEDED;
  const failed: TaskRunStatus = TaskRunStatus.FAILED;
  const canceled: TaskRunStatus = TaskRunStatus.CANCELED;

  const pendingValue: "pending" = TaskRunStatus.PENDING;
  const runningValue: "running" = TaskRunStatus.RUNNING;
  const pausedValue: "paused" = TaskRunStatus.PAUSED;
  const suspendedValue: "suspended" = TaskRunStatus.SUSPENDED;
  const sleepingValue: "sleeping" = TaskRunStatus.SLEEPING;
  const completedValue: "completed" = TaskRunStatus.COMPLETED;
  const succeededValue: "succeeded" = TaskRunStatus.SUCCEEDED;
  const failedValue: "failed" = TaskRunStatus.FAILED;
  const canceledValue: "canceled" = TaskRunStatus.CANCELED;
}

function testTaskRegistration() {
  const greet = task({ name: "greet" }, (_ctx, name: string): string => `Hello, ${name}!`);

  const greetName: string = greet.name;

  const asyncGreet = task(
    { name: "asyncGreet" },
    async (_ctx, name: string): Promise<string> => `Hello, ${name}!`,
  );

  const retryTask = task(
    {
      name: "retryTask",
      retry: {
        maxRetries: 3,
        waitDurationMs: 1000,
        backoffScaling: 2.0,
      },
    },
    async (_ctx, data: number[]): Promise<number> => data.reduce((a, b) => a + b, 0),
  );

  const timeoutTask = task(
    {
      name: "timeoutTask",
      timeoutSeconds: 60,
    },
    async (_ctx): Promise<void> => {},
  );

  const proTask = task(
    {
      name: "proTask",
      plan: "pro",
    },
    async (_ctx, input: { x: number; y: number }): Promise<number> => input.x + input.y,
  );

  const fullOptionsTask = task(
    {
      name: "fullOptionsTask",
      retry: {
        maxRetries: 5,
        waitDurationMs: 500,
        backoffScaling: 1.5,
      },
      timeoutSeconds: 120,
      plan: "standard",
    },
    async <T>(_ctx: TaskContext, items: T[]): Promise<T[]> => items.reverse(),
  );
}

// run() infers its result from the registered task, for sync and async
// task bodies alike. These use real task() results rather than hand-cast
// definitions, so they cover inference end to end.
async function testRunInference(ctx: TaskContext) {
  const greet = task({ name: "greetInference" }, (_ctx, name: string): string => `Hi ${name}`);
  const count = task({ name: "countInference" }, async (_ctx, n: number): Promise<number> => n);

  const greeting: string = await ctx.run(greet, "a");
  const total: number = await ctx.run(count, 1);

  // @ts-expect-error the result is a string, not a number
  const wrongResult: number = await ctx.run(greet, "a");
  // @ts-expect-error input types come from the task's signature
  await ctx.run(greet, 1);
  // @ts-expect-error input count comes from the task's signature
  await ctx.run(greet, "a", "b");
}

// Variadic tasks are supported; their arguments keep their element type.
const variadicTask = task({ name: "variadicTask" }, (_ctx: TaskContext, ...values: number[]) =>
  values.reduce((a, b) => a + b, 0),
);

async function testVariadicTask(ctx: TaskContext) {
  const run: number = await ctx.run(variadicTask, 1, 2, 3);
  const noArgs: number = await ctx.run(variadicTask);
  const handled: number = await variadicTask.func(ctx, 1, 2);

  // @ts-expect-error argument element types are still checked
  await ctx.run(variadicTask, "not a number");
}

async function testTaskContext() {
  const definition = {} as TaskDefinition<[number, number], number>;

  const mockContext: TaskContext = {
    metadata: {},
    run: async <TArgs extends unknown[], TResult>(
      taskDef: TaskDefinition<TArgs, TResult>,
      ...args: TArgs
    ): Promise<TResult> => taskDef.func(mockContext, ...args),
  };

  const run: number = await mockContext.run(definition, 1, 2);
  const handled: number = await definition.func(mockContext, 1, 2);

  // @ts-expect-error a definition is not callable; scheduling goes through the context
  await definition(mockContext, 1, 2);

  const typed = {} as TaskDefinition<[string, number], boolean>;
  const typedRun: boolean = await mockContext.run(typed, "arg", 1);

  // @ts-expect-error argument types are checked against the definition
  await mockContext.run(typed, 1, "arg");
  // @ts-expect-error argument count is checked against the definition
  await mockContext.run(typed, "arg");

  // @ts-expect-error context metadata is readonly
  mockContext.metadata = {};
  // @ts-expect-error task run ID is readonly
  mockContext.metadata.taskRunId = "trn-next";
}

function testTaskRegistry() {
  const registry = TaskRegistry.getInstance();

  const myTask: TaskFunction<[string], string> = (_ctx, name: string) => `Hello, ${name}`;
  registry.register(myTask as TaskFunction, { name: "myTask" });

  const metadata: TaskMetadata | undefined = registry.get("myTask");
  if (metadata) {
    const name: string = metadata.name;
    const func: TaskFunction = metadata.func;
    const options: TaskOptions | undefined = metadata.options;
  }

  const hasTask: boolean = registry.has("myTask");
  const taskNames: string[] = registry.getAllTaskNames();
  const allTasks: TaskMetadata[] = registry.getAllTasks();
  registry.clear();
}

function testTaskTypes() {
  const syncTask: TaskFunction<[number, number], number> = (_ctx, a, b) => a + b;
  const asyncTask: TaskFunction<[string], Promise<string>> = async (_ctx, s) => s.toUpperCase();

  const taskInput: TaskInput = {
    task_name: "myTask",
    input: [1, 2, 3],
  };

  const retry: Retry = {
    maxRetries: 3,
    waitDurationMs: 1000,
    backoffScaling: 1.5,
  };

  const options: RegisterTaskOptions = {
    name: "testTask",
    retry: {
      maxRetries: 3,
      waitDurationMs: 1000,
    },
    timeoutSeconds: 60,
    plan: "starter",
  };

  const runTaskRequest: RunTaskRequest = {
    task: "workflow-slug/task-name",
    input: ["arg1", "arg2"],
  };

  const taskSlug: TaskSlug = "my-workflow/my-task";
  const taskData: TaskData = ["arg1", 42, { nested: true }];

  type CallbackRequestCheck = CallbackRequest;
  type GetInputResponseCheck = GetInputResponse;
  type RunSubtaskRequestCheck = RunSubtaskRequest;
  type RunSubtaskResponseCheck = RunSubtaskResponse;
  type GetSubtaskResultRequestCheck = GetSubtaskResultRequest;
  type GetSubtaskResultResponseCheck = GetSubtaskResultResponse;
  type RegisterTasksRequestCheck = RegisterTasksRequest;
}

function testErrorTypes() {
  const renderError = new RenderError("Something went wrong");
  const renderErrorMsg: string = renderError.message;
  const renderErrorName: string = renderError.name;

  const taskRunError = new TaskRunError("Task failed", "task-run-123", "Division by zero");
  const taskRunErrorMsg: string = taskRunError.message;
  const taskRunErrorId: string | undefined = taskRunError.taskRunId;
  const taskRunErrorDetail: string | undefined = taskRunError.taskError;

  const clientError = new ClientError("Not found", 404, {
    detail: "Resource not found",
  });
  const clientErrorMsg: string = clientError.message;
  const clientErrorCode: number = clientError.statusCode;
  const clientErrorResponse: any = clientError.response;

  const serverError = new ServerError("Internal error", 500, {
    detail: "Database unavailable",
  });
  const serverErrorMsg: string = serverError.message;
  const serverErrorCode: number = serverError.statusCode;
  const serverErrorResponse: any = serverError.response;

  const timeoutError = new TimeoutError("Request timed out after 30s");
  const timeoutErrorMsg: string = timeoutError.message;

  const abortError = new AbortError();
  const abortErrorMsg: string = abortError.message;
  const abortErrorName: string = abortError.name;

  const isRenderError: boolean = renderError instanceof RenderError;
  const isError: boolean = renderError instanceof Error;
  const taskRunIsRenderError: boolean = taskRunError instanceof RenderError;
  const clientIsRenderError: boolean = clientError instanceof RenderError;
  const serverIsRenderError: boolean = serverError instanceof RenderError;
  const timeoutIsRenderError: boolean = timeoutError instanceof RenderError;
}

function testVersionUtils() {
  const version: string = VERSION;
  const userAgent: string = getUserAgent();
}

async function testObjectClient() {
  const render = new Render({ token: "test" });
  const objects = render.experimental.storage.objects;

  const putBufferResult: PutObjectResult = await objects.put({
    ownerId: "tea-xxxxx",
    region: "oregon",
    key: "path/to/file.png",
    data: Buffer.from("binary content"),
    contentType: "image/png",
  });

  const etag: string | undefined = putBufferResult.etag;

  await objects.put({
    ownerId: "tea-12345",
    region: "frankfurt",
    key: "data.bin",
    data: new Uint8Array([1, 2, 3, 4]),
  });

  await objects.put({
    ownerId: "tea-abcde",
    region: "ohio",
    key: "text.txt",
    data: "Hello, World!",
    size: 13,
    contentType: "text/plain",
  });

  const mockStream = {} as Readable;
  await objects.put({
    ownerId: "tea-stream",
    region: "singapore",
    key: "large-file.zip",
    data: mockStream,
    size: 1024 * 1024,
  });

  const objectData: ObjectData = await objects.get({
    ownerId: "tea-xxxxx",
    region: "oregon",
    key: "path/to/file.png",
  });

  const data: Buffer = objectData.data;
  const size: number = objectData.size;
  const contentType: string | undefined = objectData.contentType;

  await objects.delete({
    ownerId: "tea-xxxxx",
    region: "virginia",
    key: "old-file.txt",
  });
}

async function testScopedObjectClient() {
  const render = new Render({ token: "test" });

  const scopedObjects: ScopedObjectClient = render.experimental.storage.objects.scoped({
    ownerId: "tea-xxxxx",
    region: "oregon",
  });

  const putResult: PutObjectResult = await scopedObjects.put({
    key: "file.png",
    data: Buffer.from("content"),
    contentType: "image/png",
  });

  const objectData: ObjectData = await scopedObjects.get({
    key: "file.png",
  });

  await scopedObjects.delete({
    key: "file.png",
  });
}

function testObjectTypes() {
  const regions: Region[] = ["frankfurt", "oregon", "ohio", "singapore", "virginia"];

  const identifier: ObjectIdentifier = {
    ownerId: "tea-xxxxx",
    region: "oregon",
    key: "my/file/path.txt",
  };

  const scope: ObjectScope = {
    ownerId: "tea-yyyyy",
    region: "frankfurt",
  };

  const bufferInput: PutObjectInputBuffer = {
    ownerId: "tea-xxxxx",
    region: "oregon",
    key: "file.bin",
    data: Buffer.from([1, 2, 3]),
    size: 3,
    contentType: "application/octet-stream",
  };

  const streamInput: PutObjectInputStream = {
    ownerId: "tea-xxxxx",
    region: "oregon",
    key: "large.bin",
    data: {} as Readable,
    size: 1000,
    contentType: "application/octet-stream",
  };

  const putInput: PutObjectInput = bufferInput;
  const putInputStream: PutObjectInput = streamInput;

  const getInput: GetObjectInput = {
    ownerId: "tea-xxxxx",
    region: "oregon",
    key: "file.bin",
  };

  const deleteInput: DeleteObjectInput = {
    ownerId: "tea-xxxxx",
    region: "oregon",
    key: "file.bin",
  };

  const uploadUrl: PresignedUploadUrl = {
    url: "https://s3.amazonaws.com/bucket/key?signature=xxx",
    expiresAt: new Date(),
    maxSizeBytes: 10 * 1024 * 1024,
  };

  const downloadUrl: PresignedDownloadUrl = {
    url: "https://s3.amazonaws.com/bucket/key?signature=xxx",
    expiresAt: new Date(),
  };

  const objectData: ObjectData = {
    data: Buffer.from("content"),
    size: 7,
    contentType: "text/plain",
  };

  const putResult: PutObjectResult = {
    etag: '"abc123"',
  };

  const scopedPut: ScopedPutObjectInput = {
    key: "file.txt",
    data: Buffer.from("hello"),
  };

  const scopedGet: ScopedGetObjectInput = {
    key: "file.txt",
  };

  const scopedDelete: ScopedDeleteObjectInput = {
    key: "file.txt",
  };
}

function testClientOptions() {
  const fullOptions: ClientOptions = {
    token: "my-api-token",
    baseUrl: "https://custom.api.render.com",
    useLocalDev: true,
    localDevUrl: "http://localhost:8080",
  };

  const minimalOptions: ClientOptions = {};
  const tokenOnly: ClientOptions = {
    token: "my-token",
  };

  const localDevOptions: ClientOptions = {
    useLocalDev: true,
    localDevUrl: "http://localhost:3000",
  };
}

function testListTaskRunsParams() {
  const fullParams: ListTaskRunsParams = {
    cursor: "cursor-abc123",
    limit: 100,
    taskSlug: ["tsk-123", "my-workflow/task-a", "my-workflow/task-b:SHA456"],
    rootTaskRunId: ["root-run-1", "root-run-2"],
    ownerId: ["owner-1"],
    workflowVersionId: ["ver-1", "ver-2"],
    workflowId: ["wf-1"],
  };

  const emptyParams: ListTaskRunsParams = {};
  const paginationParams: ListTaskRunsParams = {
    cursor: "next-page",
    limit: 25,
  };
  const taskFilterParams: ListTaskRunsParams = {
    taskSlug: ["my-workflow/my-task"],
  };
}

function testGenericTaskFunctions() {
  const processArray = task(
    { name: "processArray" },
    <T>(_ctx: TaskContext, items: T[], transform: (item: T) => T): T[] => items.map(transform),
  );

  const fetchItems = task(
    { name: "fetchItems" },
    async <T>(_ctx: TaskContext, _ids: string[]): Promise<T[]> => {
      return [] as T[];
    },
  );

  interface HasId {
    id: string;
  }

  const findById = task(
    { name: "findById" },
    <T extends HasId>(_ctx: TaskContext, items: T[], id: string): T | undefined => {
      return items.find((item) => item.id === id);
    },
  );
}

async function testAsyncWorkflowPatterns() {
  const render = new Render({ token: "test" });

  const result1 = await render.workflows.runTask("workflow/step1", ["input"]);
  const result2 = await render.workflows.runTask("workflow/step2", [result1.results]);

  const [_resultA, _resultB, _resultC] = await Promise.all([
    render.workflows.runTask("workflow/taskA", ["a"]),
    render.workflows.runTask("workflow/taskB", ["b"]),
    render.workflows.runTask("workflow/taskC", ["c"]),
  ]);

  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 30_000);

  try {
    const timedResult = await render.workflows.runTask(
      "workflow/long-running",
      ["data"],
      controller.signal,
    );
  } catch (error) {
    if (error instanceof AbortError) {
      console.log("Task was aborted");
    }
  } finally {
    clearTimeout(timeoutId);
  }

  const taskRun = await render.workflows.runTask("workflow/async-task", []);
  let currentStatus = taskRun.status;
  while (currentStatus === "running" || currentStatus === "pending") {
    const details = await render.workflows.getTaskRun(taskRun.id);
    currentStatus = details.status;
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
}

type AssertEqual<T, U> = T extends U ? (U extends T ? true : false) : false;

type TaskRunIdIsString = AssertEqual<TaskRun["id"], string>;
type ObjectRegionType = AssertEqual<
  Region,
  "frankfurt" | "oregon" | "ohio" | "singapore" | "virginia"
>;
type OwnerIdFormat = AssertEqual<ObjectIdentifier["ownerId"], `tea-${string}`>;

type RunTaskReturnsDetails =
  Awaited<ReturnType<WorkflowsClient["runTask"]>> extends TaskRunDetails ? true : never;
type GetTaskRunReturnsDetails =
  Awaited<ReturnType<WorkflowsClient["getTaskRun"]>> extends TaskRunDetails ? true : never;
type ListTaskRunsReturnsArray =
  Awaited<ReturnType<WorkflowsClient["listTaskRuns"]>> extends TaskRunWithCursor[] ? true : never;

type TaskRunErrorExtendsRender = TaskRunError extends RenderError ? true : never;
type ClientErrorExtendsRender = ClientError extends RenderError ? true : never;
type ServerErrorExtendsRender = ServerError extends RenderError ? true : never;
type TimeoutErrorExtendsRender = TimeoutError extends RenderError ? true : never;
type RenderErrorExtendsError = RenderError extends Error ? true : never;
