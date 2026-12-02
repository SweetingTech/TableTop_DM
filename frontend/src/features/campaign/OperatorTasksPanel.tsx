import { useCallback, useRef, useState, type FormEvent } from "react";
import { Panel, Status } from "../../components/ui/Primitives";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/States";
import { changeOperatorTask, createOperatorTask, listOperatorTasks, type CampaignScope, type OperatorGrant, type OperatorTask, type WorldOutcome } from "./api";
import { useCampaignRead } from "./useCampaignRead";

function readOutcome(text: string): WorldOutcome | undefined {
  if (!text.trim()) return undefined;
  const value: unknown = JSON.parse(text);
  if (!value || typeof value !== "object" || !("conditions" in value) || !Array.isArray(value.conditions) || !value.conditions.length) {
    throw new Error("Enter a verification request with at least one condition.");
  }
  return value as WorldOutcome;
}

function outcomeLabel(reason: string) {
  const labels: Record<string, string> = {
    postcondition_unmet: "The requested outcome has not happened.",
    outcome_required: "The AI DM needs conditions it can verify.",
    authority_unavailable: "This step needs authority the AI DM does not have.",
    operator_provider_unconfigured: "Configure a model for the AI DM worker and retry.",
    operator_provider_unavailable: "The configured model could not respond. Retry when it is available.",
    invalid_operator_plan: "The proposed steps did not meet the tool or outcome requirements.",
    tool_failed: "The requested tool step failed.",
    tool_rejected: "The world rejected this tool step.",
    verification_failed: "The worker could not verify this step.",
  };
  return labels[reason] ?? reason.replaceAll("_", " ");
}

function TaskRow({ task, scope, updated }: { task: OperatorTask; scope: CampaignScope; updated: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [answer, setAnswer] = useState("");
  const [outcome, setOutcome] = useState("");
  const { progress } = task;
  const active = progress.active_branch_id === scope.branchId;
  const mayRetry = active && ["FAILED", "BLOCKED"].includes(task.status) && !progress.question;
  const mayCancel = ["QUEUED", "RUNNING", "BLOCKED"].includes(task.status);

  async function action(kind: "retry" | "cancel" | "clarification") {
    setBusy(true);
    setError("");
    try {
      await changeOperatorTask(scope.worldId, task, kind, kind === "clarification" ? {
        answer: answer.trim(), outcome: readOutcome(outcome),
      } : undefined);
      setAnswer("");
      setOutcome("");
      updated();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to update the task.");
    } finally {
      setBusy(false);
    }
  }

  return <li><details className="campaign-task">
    <summary><span>{task.request.instruction}</span><Status value={task.status} /></summary>
    <div className="campaign-task-detail">
      {!active ? <p className="muted">This task belongs to an earlier timeline.</p> : null}
      {progress.failure ? <p className="field-error">{progress.failed_step ? `Step ${progress.failed_step}. ` : ""}{outcomeLabel(progress.failure)}</p> : null}
      {progress.receipts.length ? <ol className="campaign-receipts" aria-label="Verified steps">{progress.receipts.map(item => <li key={item.number}><code>{item.receipt.tool}</code> <span className="muted">{item.verification.toLowerCase().replaceAll("_", " ")}</span></li>)}</ol> : <p className="muted">No verified steps yet.</p>}
      {progress.last_receipt ? <details><summary>{progress.last_receipt.status === "PENDING" ? "Pending outcome" : "Last step result"}</summary><pre>{JSON.stringify(progress.last_receipt.output, null, 2)}</pre></details> : null}
      {progress.question && active && task.status === "BLOCKED" ? <form className="campaign-form" onSubmit={event => { event.preventDefault(); void action("clarification"); }}>
        <label>{progress.question}<textarea required maxLength={4000} value={answer} onChange={event => setAnswer(event.target.value)} /></label>
        <label>Outcome conditions (JSON){progress.failure === "outcome_required" ? " · required" : " · optional"}<textarea rows={3} required={progress.failure === "outcome_required"} value={outcome} onChange={event => setOutcome(event.target.value)} /></label>
        <button type="submit" className="button primary" disabled={busy || !answer.trim()}>Send clarification</button>
      </form> : null}
      <div className="campaign-actions">
        {mayRetry ? <button type="button" className="button" disabled={busy} onClick={() => void action("retry")}>Retry task</button> : null}
        {mayCancel ? <button type="button" className="button" disabled={busy} onClick={() => void action("cancel")}>Cancel task</button> : null}
      </div>
      {error ? <p role="alert" className="field-error">{error}</p> : null}
    </div>
  </details></li>;
}

export function OperatorTasksPanel({ scope, grant }: { scope: CampaignScope; grant: OperatorGrant }) {
  const load = useCallback((signal: AbortSignal) => listOperatorTasks(scope.worldId, signal), [scope.worldId]);
  const tasks = useCampaignRead(load);
  const [instruction, setInstruction] = useState("");
  const [outcome, setOutcome] = useState("");
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState("");
  const [sent, setSent] = useState(false);
  const request = useRef<{ text: string; key: string } | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const text = instruction.trim();
    if (!text || !scope.runId || !grant.enabled || sending) return;
    setSending(true);
    setSent(false);
    setProblem("");
    try {
      const conditions = readOutcome(outcome);
      const fingerprint = JSON.stringify([scope.branchId, scope.runId, text, conditions]);
      if (request.current?.text !== fingerprint) request.current = { text: fingerprint, key: `instruction:${crypto.randomUUID()}` };
      await createOperatorTask(scope, text, conditions, request.current.key);
      request.current = null;
      setInstruction("");
      setOutcome("");
      setSent(true);
      tasks.reload();
    } catch (reason) {
      setProblem(reason instanceof Error ? reason.message : "Unable to queue the instruction.");
    } finally {
      setSending(false);
    }
  }

  return <Panel title="AI DM instructions">
    <div className="campaign-panel-body">
      {!grant.enabled ? <p>The AI DM is disabled for this world.</p> : !scope.runId ? <p>Start a live run to give the AI DM an instruction.</p> :
        <form className="campaign-form" onSubmit={submit}>
          <label>Instruction<textarea value={instruction} onChange={event => setInstruction(event.target.value)} rows={3} maxLength={4000} required /></label>
          <details><summary>Set a specific outcome</summary><label>Outcome conditions (JSON)<textarea value={outcome} onChange={event => setOutcome(event.target.value)} rows={3} /></label></details>
          <button type="submit" className="button primary" disabled={sending || !instruction.trim() || Boolean(tasks.error)}>{sending ? "Queuing instruction…" : "Queue instruction"}</button>
        </form>}
      {problem ? <p role="alert" className="field-error">{problem}</p> : null}
      {sent ? <p role="status">Instruction queued.</p> : null}
      {tasks.loading ? <LoadingState label="Loading private AI DM tasks" /> : null}
      {tasks.error ? <ErrorState message={tasks.error} retry={tasks.reload} /> : null}
      {!tasks.error && tasks.data ? tasks.data.length ? <ul className="campaign-task-list">{tasks.data.map(task => <TaskRow key={task.task_id} task={task} scope={scope} updated={tasks.reload} />)}</ul>
        : <EmptyState title="No AI DM tasks" detail="Queued instructions and their verified results appear here." /> : null}
    </div>
  </Panel>;
}
