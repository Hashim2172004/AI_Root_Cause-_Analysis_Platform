export const levels = ["critical", "high", "medium", "low"] as const;
export const states = ["open", "investigating", "resolved"] as const;
export type Level = (typeof levels)[number];
export type Status = (typeof states)[number];
export type Item = {
  id: string;
  title: string;
  service: string;
  environment: string;
  status: Status;
  severity: Level;
  created_at: string;
  resolved_at: string | null;
  owner_id: string | null;
  revision: number;
};
export type EventRow = {
  actor_id: string;
  action: string;
  occurred_at: string;
  revision: number;
};
export type Member = { id: string; name: string };
export type Workspace = { id: string; name: string; role: string };
export type Session = { token: string; id: string; workspaces: Workspace[] };
export const demo: Session = {
  token: "",
  id: "0",
  workspaces: [{ id: "demo", name: "Demo workspace", role: "investigator" }],
};
export const people = [
  "Alex Morgan",
  "Priya Shah",
  "James Chen",
  "Olivia Davis",
  "Noah Brooks",
].map((name, i) => ({ id: String(i), name }));
export const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
export function ago(t: string) {
  const minutes = Math.floor((Date.now() - Date.parse(t)) / 60000);
  return minutes < 1
    ? "Just now"
    : minutes < 60
      ? minutes + "m ago"
      : minutes < 1440
        ? Math.floor(minutes / 60) + "h ago"
        : Math.floor(minutes / 1440) + "d ago";
}
export function samples(): Item[] {
  const titles = [
    ["Elevated error rate on checkout", "Checkout API"],
    ["Database connection pool exhausted", "PostgreSQL"],
    ["High latency in payment processing", "Payment Service"],
    ["Authentication timeout spike", "Auth Service"],
    ["Memory usage above threshold", "Redis Cache"],
    ["Delayed order confirmations", "Order Service"],
    ["Intermittent gateway errors", "API Gateway"],
    ["Failed inventory sync", "Inventory API"],
    ["Slow checkout response", "Checkout API"],
    ["Webhook delivery failures", "Payment Service"],
    ["Increased cache eviction rate", "Redis Cache"],
    ["Replica lag above threshold", "PostgreSQL"],
  ];
  const rows: Item[] = [];
  const now = Date.now();
  [
    4, 6, 3, 5, 8, 4, 6, 3, 7, 5, 9, 6, 4, 7, 5, 3, 4, 6, 2, 4, 6, 4, 5, 7, 3,
    2, 4, 6, 3, 4,
  ].forEach((count, day) => {
    for (let i = 0; i < count; i++) {
      const n = rows.length;
      const [title, service] = titles[n % titles.length];
      const date = new Date(now);
      if (day) {
        date.setDate(date.getDate() - day);
        date.setHours(22 - i * 2, 15, 0, 0);
      } else date.setTime(now - [6, 23, 52, 125][i] * 60000);
      const status: Status =
        n < 3 || n === 5 || n === 9 || n === 12 || n === 16 || n === 23
          ? n % 2
            ? "open"
            : "investigating"
          : "resolved";
      rows.push({
        id: "INC-" + (1048 - n),
        title,
        service,
        environment: n % 6 === 3 ? "Staging" : "Production",
        status,
        severity:
          levels[[0, 1, 1, 2, 3, 2, 2, 3, 1, 2, 3, 2, 3, 2, 1, 3][n % 16]],
        created_at: date.toISOString(),
        resolved_at:
          status === "resolved"
            ? new Date(
                date.getTime() +
                  Math.min(
                    3600000 * (1 + (n % 6)),
                    (now - date.getTime()) * 0.7,
                  ),
              ).toISOString()
            : null,
        owner_id: n % 5 === 1 ? null : String(n % 5),
        revision: 1,
      });
    }
  });
  return rows;
}
export async function request<T>(
  path: string,
  token = "",
  workspace = "",
  method = "GET",
  body?: unknown,
): Promise<T> {
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = "Bearer " + token;
  if (workspace) headers["X-Workspace-ID"] = workspace;
  if (body) headers["Content-Type"] = "application/json";
  const r = await fetch("/v1/" + path, {
    method,
    headers,
    body: JSON.stringify(body),
  });
  if (!r.ok) {
    if (r.status === 401 && token) window.dispatchEvent(new Event("expired"));
    if (path.startsWith("knowledge") && [409, 422, 503].includes(r.status)) {
      const result = await r.json();
      if (
        typeof result.detail === "string" &&
        result.detail !== "validation_error"
      )
        throw new Error(result.detail);
    }
    throw new Error(
      (
        {
          401: "Check your username and password.",
          403: "Access denied for this workspace.",
          409: "This incident changed. Close it and refresh before editing.",
          422: "Check the required fields and try again.",
          503: "Database unavailable. Please retry.",
        } as Record<number, string>
      )[r.status] || "Request failed (" + r.status + "). Please retry.",
    );
  }
  return r.status === 204 ? (undefined as T) : await r.json();
}
export async function fetchItems(token: string, w: string) {
  const rows: Item[] = [];
  let cursor: string | null = null;
  do {
    const page: { items: Item[]; next_cursor: string | null } = await request(
      "incidents?limit=100" + (cursor ? "&cursor=" + cursor : ""),
      token,
      w,
    );
    rows.push(...page.items);
    cursor = page.next_cursor;
  } while (cursor);
  return rows.sort(
    (a, b) => Date.parse(b.created_at) - Date.parse(a.created_at),
  );
}
