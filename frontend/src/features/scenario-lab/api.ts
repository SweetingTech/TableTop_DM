import { apiRequest, unpackItems } from "../../core/api/client";
import { withDemoFallback } from "../../core/api/fallback";
import type { CohortReport, JobSummary, ScenarioSummary, Sourced } from "../../core/api/types";
import { demoCohortReport, demoScenarios } from "../../core/demo/fixtures";

export type ScenarioLaunch = { job: JobSummary | null; report: CohortReport | null };

export async function loadScenarios(): Promise<Sourced<ScenarioSummary[]>> {
  return withDemoFallback(
    async () => unpackItems(await apiRequest<ScenarioSummary[] | { items?: ScenarioSummary[] }>("/scenarios")),
    () => demoScenarios.filter(item => item.scenario_id === "tabletop.player-onboarding"),
    "Scenario definitions",
  );
}

export function checkReport(scenario: ScenarioSummary, report?: CohortReport | null) {
  if (report && (report.scenario_id !== scenario.scenario_id || report.scenario_version !== scenario.version)) {
    throw new Error("The returned report belongs to a different scenario or version.");
  }
  return report ?? null;
}

export async function launchScenario(scenario: ScenarioSummary, cohortSize: number, seeds: number[],
                                     preview = false): Promise<Sourced<ScenarioLaunch>> {
  if (preview) {
    const report = demoCohortReport(cohortSize, seeds);
    return { source: "demo", reason: "Offline preview. No live trials were submitted.", data: { job: null, report } };
  }
  const payload = await apiRequest<CohortReport | JobSummary | { job?: JobSummary; report?: CohortReport }>(
    `/scenarios/${encodeURIComponent(scenario.scenario_id)}/run`, {
      method: "POST", body: JSON.stringify({
        version: scenario.version, cohort_size: cohortSize, seeds, queue: Boolean(scenario.queue_available),
      }),
    });
  const job = "job_id" in payload ? payload : "job" in payload ? payload.job ?? null : null;
  const report = checkReport(scenario, "scenario_id" in payload ? payload : payload.report ?? job?.report);
  if (!job && !report) throw new Error("The server did not acknowledge this run.");
  return { source: "live", data: { job, report } };
}

export async function loadJob(jobId: string): Promise<JobSummary> {
  if (!/^[0-9a-f-]{36}$/i.test(jobId)) throw new Error("Invalid scenario job.");
  return apiRequest<JobSummary>(`/jobs/${jobId}`, { cache: "no-store" });
}

export async function cancelJob(jobId: string): Promise<JobSummary> {
  return apiRequest<JobSummary>(`/jobs/${jobId}/cancel`, { method: "POST" });
}

export async function retryJob(jobId: string): Promise<JobSummary> {
  return apiRequest<JobSummary>(`/jobs/${jobId}/retry`, { method: "POST" });
}
