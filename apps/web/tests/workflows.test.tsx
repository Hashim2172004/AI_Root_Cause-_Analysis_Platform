import { afterEach, expect, test, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { Investigation } from "../src/Investigation";
import { Knowledge } from "../src/Knowledge";
import { Logs } from "../src/Logs";

const demo = { token: "", workspace: "demo", editable: true };
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test.each([
  ["events.exe", "data", "Select a CSV"],
  ["empty.csv", "", "non-empty"],
])("rejects %s before upload", (name, contents, reason) => {
  const api = vi.fn();
  vi.stubGlobal("fetch", api);
  const { container } = render(<Logs {...demo} />);
  fireEvent.change(container.querySelector('input[type="file"]')!, {
    target: { files: [new File([contents], name)] },
  });
  expect(screen.getByRole("alert").textContent).toContain(reason);
  expect(screen.getByRole("button", { name: "Preview logs" }).disabled).toBe(
    true,
  );
  expect(api).not.toHaveBeenCalled();
});

test("viewers cannot open investigation or search controls", () => {
  render(
    <>
      <Logs {...demo} token="viewer" editable={false} />
      <Knowledge {...demo} token="viewer" editable={false} />
    </>,
  );
  expect(screen.getAllByText(/Only investigators/)).toHaveLength(2);
  expect(screen.queryByRole("button")).toBeNull();
});

test("search sends selected retrieval method and displays abstention", async () => {
  const api = vi
    .fn()
    .mockResolvedValue(
      Response.json({
        mode: "no_match",
        method: "bm25",
        reranker: "none",
        answer: "No matching evidence found.",
        sources: [],
      }),
    );
  vi.stubGlobal("fetch", api);
  render(<Knowledge {...demo} />);
  fireEvent.click(screen.getByRole("button", { name: "BM25" }));
  fireEvent.click(screen.getByRole("button", { name: /Why are workers/ }));
  await screen.findByText("No matching evidence found.");
  expect(api.mock.calls[0][0]).toBe("/v1/knowledge/demo/ask");
  expect(JSON.parse(api.mock.calls[0][1].body).method).toBe("bm25");
});

test("investigation recovers after failure and opens cited rows", async () => {
  const onRows = vi.fn();
  const title = "Memory exhaustion";
  const report = {
    summary: "Review worker logs",
    events: 8,
    failures: 2,
    agents: { retrieval: "unavailable" },
    checks: [],
    deployments: [],
    guidance: { sources: [] },
    gaps: ["Search offline"],
    next_steps: ["Check heap"],
    analysis: {
      status: "insufficient_evidence",
      total: 1,
      hypotheses: [
        {
          title,
          score: 2,
          rank: 1,
          service: "worker",
          rows: [4, 7],
          evidence: [
            {
              kind: "log",
              points: 2,
              rows: [4],
              detail: "<b>Out of memory</b>",
            },
          ],
          next_check: "Inspect limits",
        },
      ],
    },
  };
  const api = vi
    .fn()
    .mockResolvedValueOnce(new Response(null, { status: 503 }))
    .mockResolvedValueOnce(Response.json(report));
  vi.stubGlobal("fetch", api);
  render(<Investigation {...demo} file={null} onRows={onRows} />);
  const run = screen.getByRole("button", { name: "Run investigation" });
  fireEvent.click(run);
  expect((await screen.findByRole("alert")).textContent).toContain(
    "unavailable",
  );
  fireEvent.click(run);
  await screen.findByText(/Insufficient evidence/);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByText("<b>Out of memory</b>").childElementCount).toBe(0);
  fireEvent.click(screen.getByRole("button", { name: "Row 4" }));
  expect(onRows).toHaveBeenLastCalledWith([4], title);
  fireEvent.click(
    screen.getByRole("button", { name: "Inspect all cited rows" }),
  );
  expect(onRows).toHaveBeenLastCalledWith([4, 7], title);
});
