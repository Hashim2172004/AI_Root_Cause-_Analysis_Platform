import React, { useState, useEffect, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  LayoutDashboard,
  FileText,
  Library,
  Layers,
  Server,
  PanelLeft,
  ChevronRight,
  CalendarDays,
  ChevronDown,
  Plus,
  RefreshCw,
  LogOut,
  LogIn,
  BookOpen,
  Search,
  ArrowRight,
  X,
  Activity,
  ChevronsUpDown,
  Building2,
  FlaskConical,
  Clock3,
  ArrowLeft,
  ArrowUpRight,
} from "lucide-react";
import "@fontsource-variable/inter";
import "./style.css";
import {
  levels,
  states,
  cap,
  ago,
  samples,
  people,
  demo,
  request,
  fetchItems,
  Session,
  Item,
  Member,
  EventRow,
} from "./data";
import { Charts } from "./Charts";
import { Logs } from "./Logs";
import { Knowledge, RelatedKnowledge } from "./Knowledge";

const production = import.meta.env.VITE_RCA_PRODUCTION === "true";
const brand = (
  <div className="brand">
    <svg
      viewBox="0 0 36 36"
      width="34"
      height="34"
      fill="none"
      stroke="#35d5bd"
      strokeWidth="3.3"
      strokeLinejoin="round"
      strokeLinecap="round"
    >
      <path d="M3 11 18 3l15 8-15 8zM3 18l15 8 15-8M3 25l15 8 15-8" />
    </svg>
    RootScope
  </div>
);
function App() {
  const [session, set] = useState<Session>(
    () => JSON.parse(sessionStorage.session || "null") || demo,
  );
  const [login, show] = useState(location.hash === "#login");
  const [error, fail] = useState("");
  const [busy, wait] = useState(false);
  function change(s: Session, signin = false) {
    set(s);
    if (s.token) sessionStorage.session = JSON.stringify(s);
    else sessionStorage.removeItem("session");
    show(signin);
    location.hash = signin ? "login" : "";
  }
  useEffect(() => {
    function expire() {
      change(demo, true);
      fail("Session expired. Sign in again.");
    }
    const route = () => show(location.hash === "#login");
    window.addEventListener("expired", expire);
    window.addEventListener("hashchange", route);
    return () => {
      window.removeEventListener("expired", expire);
      window.removeEventListener("hashchange", route);
    };
  }, []);
  async function signIn(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    wait(true);
    fail("");
    const credentials = Object.fromEntries(new FormData(e.currentTarget));
    try {
      const { access_token: token } = await request<{ access_token: string }>(
        "auth/login",
        "",
        "",
        "POST",
        credentials,
      );
      const me = await request<Session>("auth/me", token);
      if (!me.workspaces.length)
        throw Error("No workspace membership. Contact your administrator.");
      change({ ...me, token });
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  if (login || (production && !session.token))
    return (
      <main className="login">
        {brand}
        <form onSubmit={signIn} className="card">
          <h1>Sign in</h1>
          <p>Access your incident workspace.</p>
          {!production && (
            <details>
              <summary>First time signing in?</summary>
              <p>
                Run create-account.cmd in your project folder. Choose a
                workspace, username and password of at least 12 characters.
              </p>
            </details>
          )}
          <label>
            Username
            <input required name="username" autoComplete="username" autoFocus />
          </label>
          <label>
            Password
            <input
              type="password"
              required
              name="password"
              autoComplete="current-password"
            />
          </label>
          {error && <p role="alert">{error}</p>}
          <button className="primary" disabled={busy}>
            {busy ? "Signing in…" : "Sign in"}
            <ArrowRight />
          </button>
          {(!production || session.token) && (
            <button
              type="button"
              onClick={() => {
                fail("");
                show(false);
                location.hash = "";
              }}
            >
              <ArrowLeft />
              Back to {session.token ? "dashboard" : "demo workspace"}
            </button>
          )}
        </form>
      </main>
    );
  return (
    <Workspace
      key={session.token}
      session={session}
      auth={async () => {
        if (session.token)
          try {
            await request("auth/logout", session.token, "", "POST");
          } finally {
            change(demo, true);
          }
        else change(demo, true);
      }}
    />
  );
}

function Workspace({ session, auth }: { session: Session; auth: () => void }) {
  const [index, switchTo] = useState(0);
  const workspace = session.workspaces[index];
  return (
    <Dashboard key={workspace.id} {...{ session, auth, index, switchTo }} />
  );
}
const pages = ["Overview", "Incidents", "Services", "Logs", "Knowledge base"];
function Dashboard({
  session,
  auth,
  index,
  switchTo,
}: {
  session: Session;
  auth: () => void;
  index: number;
  switchTo: (n: number) => void;
}) {
  const { token, id } = session,
    w = session.workspaces[index],
    editable = w.role === "investigator";
  const [rows, setRows] = useState<Item[]>(() =>
    token ? [] : JSON.parse(sessionStorage.samples || "null") || samples(),
  );
  const [members, setMembers] = useState<Member[]>(token ? [] : people);
  const [error, fail] = useState(""),
    [loading, busy] = useState(!!token);
  const [page, go] = useState(
      location.hash === "#knowledge" ? 4 : location.hash === "#logs" ? 3 : 0,
    ),
    [days, period] = useState(14),
    [range, setRange] = useState(0);
  const [query, search] = useState(""),
    [status, state] = useState(""),
    [level, severity] = useState(""),
    [service, choose] = useState("");
  const [limit, more] = useState(12),
    [modal, open] = useState<Item | "new" | null>(null);
  const [collapsed, toggle] = useState(false);
  const [notice, notify] = useState("");
  const [history, log] = useState<Record<string, EventRow[]>>(() =>
    token ? {} : JSON.parse(sessionStorage.events || "{}"),
  );
  const person = (uid: string | null) =>
    members.find((m) => m.id === uid)?.name ||
    (uid ? "Former member" : "Unassigned");
  const generation = useRef(0);
  async function refresh() {
    const current = ++generation.current;
    busy(true);
    fail("");
    try {
      if (token) {
        const [items, m] = await Promise.all([
          fetchItems(token, w.id),
          request<Member[]>("workspace/members", token, w.id),
        ]);
        if (current === generation.current) {
          setRows(items);
          setMembers(m);
        }
      } else {
        await new Promise((r) => setTimeout(r, 350));
        setRows([...rows]);
      }
    } catch (e) {
      fail((e as Error).message);
    } finally {
      busy(false);
    }
  }
  useEffect(() => {
    if (token) refresh();
  }, []);
  useEffect(() => {
    if (!token) {
      sessionStorage.samples = JSON.stringify(rows);
      sessionStorage.events = JSON.stringify(history);
    }
  }, [rows, history]);
  useEffect(() => {
    const t = setTimeout(() => notify(""), 3000);
    return () => clearTimeout(t);
  }, [notice]);
  useEffect(() => more(12), [query, status, level, service, range]);
  const inRange = (n: number) => {
    const start = new Date();
    start.setDate(start.getDate() - n + 1);
    start.setHours(0, 0, 0, 0);
    return n ? rows.filter((r) => Date.parse(r.created_at) >= +start) : rows;
  };
  const recent = inRange(days);
  function navigate(n: number, s = "", l = "", svc = "", r = 0) {
    go(n);
    window.history.replaceState(
      null,
      "",
      n === 4 ? "#knowledge" : n === 3 ? "#logs" : location.pathname,
    );
    state(s);
    severity(l);
    choose(svc);
    search("");
    setRange(r);
    more(12);
    if (innerWidth < 800) toggle(false);
    window.scrollTo(0, 0);
  }
  const filtered = inRange(range).filter(
    (i) =>
      (!status || status === i.status) &&
      (!level || level === i.severity) &&
      (!service || service === i.service) &&
      [i.title, i.id, i.service, i.environment, person(i.owner_id)]
        .join(" ")
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );
  const services = [...new Set(rows.map((i) => i.service))].sort();
  const name = token ? person(id) : "Demo user";
  const store = (item: Item, action: string) => {
    generation.current++;
    setRows(
      [item, ...rows.filter((i) => i.id !== item.id)].sort(
        (a, b) => Date.parse(b.created_at) - Date.parse(a.created_at),
      ),
    );
    if (!token)
      log({
        ...history,
        [item.id]: [
          ...(history[item.id] || initial(item)),
          {
            actor_id: id,
            action,
            occurred_at: new Date().toISOString(),
            revision: item.revision,
          },
        ],
      });
    open(null);
    notify(item.revision === 1 ? "Incident created" : "Incident updated");
  };
  const initial = (i: Item) =>
    i.revision === 1 && i.id.startsWith("INC-") && Number(i.id.slice(4)) > 1048
      ? []
      : [
          {
            actor_id: "0",
            action: "created",
            occurred_at: i.created_at,
            revision: 1,
          },
        ];
  const dateSelect = (value: number, change: (n: number) => void) => (
    <div className="select date">
      <CalendarDays />
      {value ? "Last " + value + " days" : "All time"}
      <ChevronDown />
      <select
        aria-label="Time period"
        value={value}
        onChange={(e) => change(+e.target.value)}
      >
        {(page ? [0, 7, 14, 30] : [7, 14, 30]).map((n) => (
          <option key={n} value={n}>
            {n ? "Last " + n + " days" : "All time"}
          </option>
        ))}
      </select>
    </div>
  );
  return (
    <div className={"shell " + (collapsed ? "toggle" : "")}>
      {collapsed && (
        <button
          className="shade"
          aria-label="Close menu"
          onClick={() => toggle(false)}
        />
      )}
      <aside>
        {brand}
        <div className="workspace select">
          <Building2 />
          <span>{w.name}</span>
          <ChevronsUpDown />
          <select
            aria-label="Workspace"
            value={index}
            onChange={(e) =>
              +e.target.value < 0 ? auth() : switchTo(+e.target.value)
            }
          >
            {session.workspaces.map((x, n) => (
              <option key={x.id} value={n}>
                {x.name}
              </option>
            ))}
            {!token && <option value="-1">Sign in</option>}
          </select>
        </div>
        <small>WORKSPACE</small>
        {pages.map((p, i) => {
          const Icon = [LayoutDashboard, Layers, Server, FileText, Library][i];
          return (
            <button
              key={p}
              className={page === i ? "nav active" : "nav"}
              onClick={() => navigate(i)}
            >
              <Icon />
              {p}
              {i === 1 && (
                <em>{rows.filter((x) => x.status !== "resolved").length}</em>
              )}
            </button>
          );
        })}
        <div className="bottom">
          {!token && (
            <div className="demo">
              <b>
                <FlaskConical />
                Demo mode
              </b>
              <p>Sample data only. Changes stay in this tab.</p>
              <button onClick={auth}>
                Sign in <ArrowRight />
              </button>
            </div>
          )}
          <a className="nav" target="_blank" href="/docs">
            <BookOpen />
            API docs <ArrowUpRight />
          </a>
          <div className="user">
            <Avatar name={name} />
            <span>
              {name}
              <sub>{cap(w.role)}</sub>
            </span>
            <button
              aria-label={token ? "Sign out" : "Sign in"}
              title={token ? "Sign out" : "Sign in"}
              onClick={auth}
            >
              {token ? <LogOut /> : <LogIn />}
            </button>
          </div>
        </div>
      </aside>
      <main className="main">
        <header>
          <button
            aria-label="Toggle navigation"
            onClick={() => toggle(!collapsed)}
          >
            <PanelLeft />
          </button>
          <span>Workspace</span>
          <ChevronRight />
          {pages[page]}
          {!token && (
            <b className="demoLabel" title="Sample data in this tab only">
              Demo
            </b>
          )}
          <div className="right">
            {!token ? (
              <button onClick={auth}>
                <LogIn />
                Sign in
              </button>
            ) : (
              <span>{w.name}</span>
            )}
            {page < 3 && (
              <button
                title="Refresh data"
                aria-label="Refresh data"
                disabled={loading}
                onClick={refresh}
              >
                <RefreshCw className={loading ? "spin" : ""} />
              </button>
            )}
          </div>
        </header>
        <article>
          {page === 4 ? (
            <Knowledge token={token} workspace={w.id} editable={editable} />
          ) : page === 3 ? (
            <Logs token={token} workspace={w.id} editable={editable} />
          ) : (
            <>
              <div className="between intro">
                <div>
                  <h1>
                    {["Incident overview", "Incidents", "Services"][page]}
                  </h1>
                  <p>
                    {
                      [
                        "Monitor incident activity and resolution across your services.",
                        "Track, assign and update incidents across your workspace.",
                        "Review incident activity by affected service.",
                      ][page]
                    }
                  </p>
                </div>
                <div className="row">
                  {!page && dateSelect(days, period)}
                  {editable && (
                    <button className="primary" onClick={() => open("new")}>
                      <Plus />
                      New incident
                    </button>
                  )}
                </div>
              </div>
              {error && (
                <p role="alert">
                  {error} <button onClick={refresh}>Retry</button>
                </p>
              )}
              {loading && !rows.length ? (
                <p>Loading workspace…</p>
              ) : (
                <>
                  {page === 0 && (
                    <Charts
                      items={recent}
                      days={days}
                      filter={(s, l) => navigate(1, s, l, "", days)}
                    />
                  )}
                  {page === 2 ? (
                    <div className="services">
                      {services.map((s) => {
                        const list = rows.filter((i) => i.service === s);
                        return (
                          <button
                            className="card"
                            key={s}
                            onClick={() => navigate(1, "", "", s)}
                          >
                            <Server />
                            <h2>{s}</h2>
                            <p>
                              {list.length} incidents ·{" "}
                              {
                                list.filter((i) => i.status !== "resolved")
                                  .length
                              }{" "}
                              active
                            </p>
                            <ArrowRight />
                          </button>
                        );
                      })}
                      {!services.length && (
                        <p>Services appear when you create an incident.</p>
                      )}
                    </div>
                  ) : (
                    <section className="card table">
                      <div className="between tablehead">
                        <h2>
                          {page
                            ? "All incidents (" + filtered.length + ")"
                            : "Recent incidents"}
                        </h2>
                        {!page && (
                          <button className="link" onClick={() => navigate(1)}>
                            View all
                            <ArrowRight />
                          </button>
                        )}
                      </div>
                      {page === 1 && (
                        <div className="filters">
                          <div className="search">
                            <Search />
                            <input
                              placeholder="Search incidents…"
                              aria-label="Search incidents"
                              value={query}
                              onChange={(e) => search(e.target.value)}
                            />
                          </div>
                          {[
                            ["statuses", states, status, state],
                            ["severities", levels, level, severity],
                            ["services", services, service, choose],
                          ].map(([label, opts, val, set]: any) => (
                            <select
                              key={label}
                              aria-label={label}
                              value={val}
                              onChange={(e) => set(e.target.value)}
                            >
                              <option value="">All {label}</option>
                              {opts.map((o: string) => (
                                <option key={o} value={o}>
                                  {cap(o)}
                                </option>
                              ))}
                            </select>
                          ))}
                          {dateSelect(range, setRange)}
                          <button className="link" onClick={() => navigate(1)}>
                            Reset
                          </button>
                        </div>
                      )}
                      <div className="scroll">
                        <table>
                          <thead>
                            <tr>
                              {[
                                "Incident",
                                "Severity",
                                "Status",
                                "Service",
                                "Owner",
                                "Created",
                                "",
                              ].map((h) => (
                                <th key={h}>{h}</th>
                              ))}
                            </tr>
                          </thead>
                          <tbody>
                            {(page
                              ? filtered.slice(0, limit)
                              : recent.slice(0, 5)
                            ).map((i) => (
                              <tr key={i.id} onClick={() => open(i)}>
                                <td>
                                  <button>{i.title}</button>
                                  <sub>
                                    {i.id.startsWith("INC-")
                                      ? i.id
                                      : "INC-" + i.id.slice(0, 8).toUpperCase()}
                                  </sub>
                                </td>
                                <td>
                                  <span className={"badge " + i.severity}>
                                    <i />
                                    {cap(i.severity)}
                                  </span>
                                </td>
                                <td>
                                  <span className={"status " + i.status}>
                                    <i />
                                    {cap(i.status)}
                                  </span>
                                </td>
                                <td>{i.service}</td>
                                <td>
                                  <div className="row">
                                    {i.owner_id && (
                                      <Avatar name={person(i.owner_id)} />
                                    )}
                                    {person(i.owner_id)}
                                  </div>
                                </td>
                                <td
                                  title={new Date(
                                    i.created_at,
                                  ).toLocaleString()}
                                >
                                  {ago(i.created_at)}
                                </td>
                                <td>
                                  <ChevronRight />
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                      {!(page ? filtered : recent).length && (
                        <div className="empty">
                          <Activity />
                          No incidents to display
                        </div>
                      )}
                      {page === 1 && filtered.length > limit && (
                        <button
                          className="more"
                          onClick={() => more(limit + 12)}
                        >
                          Load more
                        </button>
                      )}
                    </section>
                  )}
                </>
              )}
            </>
          )}
        </article>
      </main>
      {notice && <div role="status">{notice}</div>}
      {modal && (
        <Editor
          item={modal === "new" ? null : modal}
          {...{ members, token, editable, person, store }}
          workspace={w.id}
          close={() => open(null)}
          events={modal === "new" ? [] : history[modal.id] || initial(modal)}
          next={
            Math.max(1048, ...rows.map((i) => Number(i.id.slice(4)) || 0)) + 1
          }
        />
      )}
    </div>
  );
}
function Avatar({ name }: { name: string }) {
  return (
    <span className={"avatar c" + (name.charCodeAt(0) % 4)}>
      {name
        .split(" ")
        .slice(0, 2)
        .map((s) => s[0])
        .join("")
        .toUpperCase()}
    </span>
  );
}

type EditorProps = {
  item: Item | null;
  members: Member[];
  token: string;
  workspace: string;
  editable: boolean;
  person: (id: string) => string;
  store: (item: Item, action: string) => void;
  close: () => void;
  events: EventRow[];
  next: number;
};
function Editor({
  item,
  members,
  token,
  workspace,
  editable,
  person,
  store,
  close,
  events,
  next,
}: EditorProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const [history, set] = useState<EventRow[]>(token ? [] : events);
  const [error, fail] = useState(""),
    [saving, wait] = useState(false);
  useEffect(() => {
    ref.current?.showModal();
    if (item && token)
      request<EventRow[]>("incidents/" + item.id + "/history", token, workspace)
        .then(set)
        .catch((e) => fail(e.message));
  }, []);
  async function save(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fields = Object.fromEntries(new FormData(e.currentTarget)) as Record<
      string,
      string
    >;
    const body: Record<string, unknown> = {};
    for (const key in fields) {
      const value = fields[key].trim() || null;
      if (!item || item[key as keyof Item] !== value) body[key] = value;
    }
    if (!Object.keys(body).length) {
      close();
      return;
    }
    if (!item && (!body.title || !body.service || !body.environment)) {
      fail("Fill in all fields.");
      return;
    }
    const action = item ? "updated " + Object.keys(body).join(", ") : "created";
    wait(true);
    fail("");
    try {
      const now = new Date().toISOString();
      if (item) body.revision = item.revision + 1;
      const result = token
        ? await request<Item>(
            item ? "incidents/" + item.id : "incidents",
            token,
            workspace,
            item ? "PATCH" : "POST",
            item ? { ...body, revision: item.revision } : body,
          )
        : ({
            ...(item || {
              id: "INC-" + next,
              created_at: now,
              revision: 1,
              status: "open",
              owner_id: null,
            }),
            ...body,
            resolved_at:
              fields.status === "resolved" ? item?.resolved_at || now : null,
          } as Item);
      store(result, action);
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  return (
    <dialog
      ref={ref}
      aria-label={item ? "Incident details" : "New incident"}
      onCancel={close}
    >
      <div className="between">
        <h2>{item ? "Incident details" : "New incident"}</h2>
        <button aria-label="Close" onClick={close}>
          <X />
        </button>
      </div>
      <form onSubmit={save}>
        {item ? (
          <>
            <h2>{item.title}</h2>
            <p>
              {item.service} · {item.environment}
            </p>
            <p>Created {new Date(item.created_at).toLocaleString()}</p>
            {editable && (
              <RelatedKnowledge
                token={token}
                workspace={workspace}
                question={item.title + " " + item.service}
              />
            )}
          </>
        ) : (
          <>
            <label>
              Incident title
              <input
                required
                name="title"
                maxLength={240}
                placeholder="Describe the issue"
              />
            </label>
            <label>
              Service
              <input
                name="service"
                required
                maxLength={120}
                placeholder="e.g. Checkout API"
              />
            </label>
            <label>
              Environment
              <input
                name="environment"
                required
                maxLength={80}
                defaultValue="Production"
              />
            </label>
          </>
        )}
        <fieldset disabled={!editable || saving}>
          <label>
            Severity
            <select name="severity" defaultValue={item?.severity || "medium"}>
              {levels.map((l) => (
                <option key={l} value={l}>
                  {cap(l)}
                </option>
              ))}
            </select>
          </label>
          {item && (
            <>
              <label>
                Status
                <select name="status" defaultValue={item.status}>
                  {states.map((s) => (
                    <option key={s} value={s}>
                      {cap(s)}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Owner
                <select name="owner_id" defaultValue={item.owner_id || ""}>
                  <option value="">Unassigned</option>
                  {members.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name}
                    </option>
                  ))}
                </select>
              </label>
            </>
          )}
        </fieldset>
        {item && (
          <div className="history">
            <h3>
              <Clock3 />
              Activity history
            </h3>
            {history.map((e) => (
              <p key={e.revision}>
                {person(e.actor_id)} {e.action.replace("owner_id", "owner")}
                <sub>{new Date(e.occurred_at).toLocaleString()}</sub>
              </p>
            ))}
          </div>
        )}
        {error && <p role="alert">{error}</p>}
        <footer>
          <button type="button" onClick={close}>
            {editable ? "Cancel" : "Close"}
          </button>
          {editable && (
            <button className="primary" disabled={saving}>
              {saving ? "Saving…" : item ? "Save changes" : "Create incident"}
            </button>
          )}
        </footer>
      </form>
    </dialog>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
