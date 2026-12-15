import { randomUUID } from "node:crypto";
import { flow, StepError } from "@renderinc/sdk/workflows";

interface Order {
  id: string;
  email: string;
  total: number;
}

// Plain functions. A workflow runs them as inline steps, in its own process.
function generateInvoice(orderId: string) {
  console.log(`Generating invoice for ${orderId}`);
  return { id: `inv-${orderId}` };
}

function chargeCard(orderId: string, total: number) {
  console.log(`Charging ${total} for ${orderId}`);
  if (Math.random() < 0.3) {
    throw new Error("card network timeout");
  }
  return { id: `ch-${orderId}` };
}

function sendReceipt(email: string, invoiceId: string) {
  console.log(`Sending receipt for ${invoiceId} to ${email}`);
}

function notifySupport(orderId: string) {
  console.log(`Receipt failed for ${orderId}`);
}

flow({ name: "fulfillOrder" }, async (ctx, order: Order) => {
  // Inline step: retries in-process, and is memoized on replay.
  const charge = await ctx.step("chargeCard", chargeCard, [order.id, order.total], {
    retry: { maxRetries: 3, waitDurationMs: 500 },
  });

  const invoice = await ctx.step("generateInvoice", generateInvoice, [order.id]);

  // Non-deterministic values belong in a step, so a replay sees the same one.
  const receiptId = await ctx.step("receiptId", () => randomUUID());

  try {
    await ctx.step("sendReceipt", sendReceipt, [order.email, invoice.id]);
  } catch (error) {
    // sendReceipt failed, so fall back to notifying support.
    // If the workflow later replays, this step isn't run again: its recorded
    // error is thrown again instead, so the workflow takes this same branch.
    if (!(error instanceof StepError)) throw error;
    await ctx.step("notifySupport", notifySupport, [order.id]);
  }

  return {
    charge: charge.id,
    invoice: invoice.id,
    receiptId,
  };
});

function sendEmail(email: string, subject: string) {
  console.log(`Emailing ${email}: ${subject}`);
}

flow({ name: "remindToFinishSignup" }, async (ctx, email: string) => {
  await ctx.step("sendWelcome", sendEmail, [email, "Welcome!"]);

  // Durable sleep: the flow can stop here and wake a day later in a new
  // attempt. That attempt reruns the flow from the top, and sendWelcome
  // returns its recorded result instead of emailing again.
  await ctx.sleep("1d");
  await ctx.step("sendReminder", sendEmail, [email, "Finish setting up your account"]);

  // A number is a duration in milliseconds.
  await ctx.sleep(6 * 24 * 60 * 60 * 1000);
  await ctx.step("sendLastReminder", sendEmail, [email, "Your account setup expires soon"]);
});

function square(a: number) {
  console.log(`running square for ${a}`);
  return a * a;
}

flow({ name: "sumSquares" }, async (ctx, a: number, b: number) => {
  console.log(`sum the square of ${a} and ${b}`);
  const aa = await ctx.step("square", square, [a]);
  const bb = await ctx.step("square", square, [b]);
  return aa + bb;
});

interface ReviewDecision {
  approved: boolean;
}

function requestReview(postId: string) {
  console.log(`Requesting a review of ${postId}`);
}

function setPostState(postId: string, state: string) {
  console.log(`Setting ${postId} to ${state}`);
  return `${postId}:${state}`;
}

flow({ name: "publishAfterReview" }, async (ctx, postId: string) => {
  await ctx.step("requestReview", requestReview, [postId]);

  // The flow can stop here and resume in a new attempt once the reviewer
  // answers. The reviewer's app sends
  // POST /flow-runs/{flowRunId}/signals/review with a JSON payload, such as
  // {"approved": true}, and the wait resolves to that payload. A wait has no
  // deadline, so race it with a sleep to give up after a week.
  // To try it by hand:
  //   render workflows signals send <flowRunId> review --payload='{"approved": true}'
  const reviewFuture = ctx.waitForSignal<ReviewDecision | undefined>("review");
  const waitFuture = ctx.sleep("7d");
  // A sleep and a signal with no payload both resolve to undefined, and
  // either archives the post.
  const decision = await Promise.race([reviewFuture, waitFuture]);

  if (decision?.approved) {
    return ctx.step("publish", setPostState, [postId, "published"]);
  }
  return ctx.step("archive", setPostState, [postId, "archived"]);
});
