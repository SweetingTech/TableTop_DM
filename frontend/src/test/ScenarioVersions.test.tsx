import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { demoCohortReport, demoScenarios } from "../core/demo/fixtures";
import ScenarioLabPage from "../features/scenario-lab/ScenarioLabPage";

const definitions = ["1.0.0", "1.1.0"].map(version => ({
  ...demoScenarios[0], scenario_id: "harbor", name: "Harbor", version,
}));

function registry(run: (input: RequestInit) => Response) {
  vi.stubGlobal("fetch", vi.fn(async (path: string, init: RequestInit) => {
    if (path.endsWith("/scenarios")) return Response.json(definitions);
    if (path.endsWith("/scenarios/harbor/run")) return run(init);
    throw new Error("Unexpected route");
  }));
  render(<ScenarioLabPage />);
}

it("keeps two versions distinct, submits the exact selection and clears old results", async () => {
  const user = userEvent.setup();
  const versions: string[] = [];
  registry(init => {
    const { version } = JSON.parse(String(init.body));
    versions.push(version);
    return Response.json({ report: { ...demoCohortReport(1, [7]), scenario_id: "harbor", scenario_version: version } });
  });
  const select = await screen.findByRole("combobox");
  for (const version of ["1.1.0", "1.0.0"]) {
    await user.selectOptions(select, "harbor@" + version);
    expect(screen.queryByTestId("scenario-results")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Run scenario" }));
    expect(await screen.findByText("Report for harbor · " + version)).toBeVisible();
  }
  expect(versions).toEqual(["1.1.0", "1.0.0"]);
});

it.each(["unavailable", "wrong version"])("rejects %s live results without a demo report", async failure => {
  const user = userEvent.setup();
  registry(() => failure === "unavailable"
    ? Response.json({ error: "unavailable" }, { status: 503 })
    : Response.json({ report: { ...demoCohortReport(1,[7]), scenario_id: "harbor", scenario_version: "1.1.0" } }));
  await user.click(await screen.findByRole("button", { name: "Run scenario" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Scenario launch failed");
  expect(screen.queryByTestId("scenario-results")).toBeNull();
  expect(screen.queryByTestId("demo-mode-banner")).toBeNull();
  expect(screen.getByRole("button", { name: "Export" })).toBeDisabled();
});
