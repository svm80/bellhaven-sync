"use client";
import { useState, useEffect, useCallback, useMemo } from "react";
import {
  Activity,
  ArrowUpRight,
  Navigation,
  ShieldCheck,
  Radio,
  Check,
  ChevronRight,
  ArrowLeft,
  Search,
  Settings,
  Map as MapIcon,
  ClipboardList,
  Building2,
  AlertTriangle,
  Database,
  X,
} from "lucide-react";
import FieldMap from "./FieldMap";
import Sheet from "./Sheet";
import {
  type Account,
  type Item,
  type Queue,
  type Decision,
  place,
  color,
  reviewed,
} from "../model";
type Panel = "Queue" | "Directory" | "History" | "Setup" | "Detail" | null;
const filters = [
  "All",
  "Pending",
  "Transfers",
  "Investigate",
  "Matched",
  "Reviewed",
];
const territories: Record<string, string> = {
  OH: "Ohio",
  IN: "Indiana",
  MI: "Michigan",
  PA: "Pennsylvania",
};
const currency = (n: number) =>
  Number.isFinite(n)
    ? n.toLocaleString("en-US", {
        style: "currency",
        currency: "USD",
        maximumFractionDigits: 0,
      })
    : "Unknown";
const address = (a: Account) =>
  [
    a.billing_street,
    a.billing_city,
    a.billing_state + " " + a.billing_zip,
  ].join(", ");
const date = (d: Date) =>
  d.toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
const labels: Record<string, string> = {
  name: "Name",
  billing_zip: "Billing ZIP",
  billing_street: "Street",
  billing_city: "City",
  billing_state: "State",
  care_type: "Care",
  parent_id: "Parent",
  phone: "Phone",
  status: "Status",
  duplicate_of_account: "Duplicate of",
  chow_current_account: "Successor",
  note: "Note",
};
function RecordCard({ a, p }: { a: Account; p: Item }) {
  const survivor = p.changes.duplicate_of_account === a.account_id;
  return (
    <article className="record">
      <p className="eyebrow">
        {survivor
          ? "Survivor"
          : a.account_id === p.target?.account_id
            ? "Current CRM record"
            : "Other candidate"}{" "}
        · {a.status}
      </p>
      <b>{a.name}</b>
      <p>
        {address(a)}
        <br />
        {a.phone || "No phone"} · {a.care_type || "No care type"}
        <br />
        {a.parent_name || "No parent"}
      </p>
      <code>{a.account_id}</code>
      {a.note && <p>{a.note}</p>}
      <div className="cash">
        <div>
          Lifetime revenue<strong>{currency(a.lifetime_revenue)}</strong>
        </div>
        <div>
          Outstanding AR<strong>{currency(a.outstanding_ar)}</strong>
        </div>
      </div>
    </article>
  );
}
function Evidence({ p }: { p: Item }) {
  const s = p.site;
  return (
    <>
      <div className="verdict" style={{ color: color(p) }}>
        {p.kind} · {p.state}
        {p.caution ? " · Confirm evidence" : ""}
      </div>
      <p className="why">{p.reason}</p>
      {p.create && (
        <Changes title="Create under Bellhaven" fields={p.create} p={p} />
      )}
      {Object.keys(p.changes).length > 0 && (
        <Changes
          title={p.create ? "Then link the original" : "Proposed change"}
          fields={p.changes}
          before={p.target}
          p={p}
        />
      )}
      {s && (
        <article className="record source">
          <p className="eyebrow">Bellhaven directory</p>
          <b>{s.name}</b>
          <p>
            {s.street}, {s.city}, {s.state} {s.zip}
            <br />
            {s.phone || "No phone listed"}
            <br />
            {s.care_offerings.join(" · ")}
          </p>
          {s.source_url.startsWith(
            "https://analyst-assessment-production.up.railway.app/communities/",
          ) && (
            <a href={s.source_url} target="_blank" rel="noreferrer">
              Open listing <ArrowUpRight size={13} />
            </a>
          )}
        </article>
      )}
      {p.target && <RecordCard a={p.target} p={p} />}
      {p.candidates
        .filter((a) => a.account_id !== p.target?.account_id)
        .map((a) => (
          <RecordCard key={a.account_id} a={a} p={p} />
        ))}
    </>
  );
}
function Changes({
  fields,
  title,
  before,
  p,
}: {
  fields: Record<string, string>;
  title: string;
  before?: Account | null;
  p: Item;
}) {
  return (
    <article className="record changes">
      <p className="eyebrow">{title}</p>
      {Object.entries(fields).map(([k, v]) => (
        <div key={k}>
          <span>{labels[k] || k}</span>
          <b>
            {before && (
              <del>
                {String(
                  (k === "parent_id"
                    ? before.parent_name
                    : before[k as keyof Account]) || "Empty",
                )}
              </del>
            )}
            {k === "parent_id" && v === p.parent
              ? "Bellhaven Senior Living"
              : v}
          </b>
        </div>
      ))}
    </article>
  );
}
function passes(p: Item, key: string) {
  if (key === "Transfers") return p.kind === "Ownership transfer";
  if (key === "Reviewed") return reviewed(p);
  if (key === "Investigate")
    return ["Investigate", "In progress", "Reconcile"].includes(p.state);
  return key === "All" || p.state === key;
}
async function fetchQueue() {
  const r = await fetch("/api/review", { cache: "no-store" });
  const result = await r.json();
  if (!r.ok) throw Error(result.error);
  return result as Queue;
}
export default function FieldApp() {
  const [data, setData] = useState<Queue | null>(null),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const [panel, setPanel] = useState<Panel>(null),
    [filter, setFilter] = useState("All"),
    [territory, setTerritory] = useState(""),
    [search, setSearch] = useState(""),
    [id, setId] = useState(""),
    [intent, setIntent] = useState(""),
    [origin, setOrigin] = useState<Panel>("Queue");
  const [historic, setHistoric] = useState<Decision | null>(null);
  useEffect(() => {
    fetchQueue()
      .then(setData)
      .catch((e) => setError(e.message));
  }, []);
  const area = useMemo(
    () =>
      data?.items.filter((p) => !territory || place(p).state === territory) ??
      [],
    [data, territory],
  );
  const visible = useMemo(
    () => area.filter((p) => passes(p, filter)),
    [area, filter],
  );
  const pending = area.filter((p) => p.state === "Pending");
  const current = historic?.item ?? area.find((p) => p.id === id);
  const event = historic ?? data?.history.find((d) => d.item.id === id);
  const open = useCallback((next: Panel) => {
    setPanel(next);
    setIntent("");
    setError("");
    setSearch("");
    setHistoric(null);
    setId("");
  }, []);
  const close = useCallback(() => {
    if (!busy) open(null);
  }, [busy, open]);
  function focus(p: Item, from: Panel = "Queue", past: Decision | null = null) {
    open("Detail");
    setOrigin(from);
    setId(p.id);
    setHistoric(past);
  }
  async function connect(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!data || busy) return;
    const token = new FormData(e.currentTarget).get("key");
    e.currentTarget.reset();
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/connect", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Review": data.nonce },
        body: JSON.stringify({ token }),
      });
      if (!response.ok)
        throw Error("Check your token and snapshot, then try again.");
      setData(await fetchQueue());
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not connect.");
    } finally {
      setBusy(false);
    }
  }
  async function decide(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!data || !current || busy) return;
    const form = new FormData(e.currentTarget);
    e.currentTarget.reset();
    setBusy(true);
    setError("");
    try {
      const r = await fetch("/api/decision", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Review": data.nonce },
        body: JSON.stringify({
          id: current.id,
          action: intent,
          token: form.get("key") || "",
          comment: form.get("reason") || "",
        }),
      });
      const result = await r.json();
      setData(await fetchQueue());
      if (!r.ok) {
        setIntent("");
        throw Error(result.error);
      }
      setIntent("");
    } catch (e) {
      setError(
        e instanceof Error ? e.message : "Check History before continuing.",
      );
    } finally {
      setBusy(false);
    }
  }
  if (!data)
    return (
      <main className="map-loading">
        {error || "Loading Bellhaven records…"}
      </main>
    );
  const rows = (panel === "Queue" ? pending : visible).filter((p) =>
    [
      ...Object.values(place(p)),
      ...p.candidates.flatMap((a) => [
        a.name,
        a.account_id,
        a.phone,
        a.parent_name,
      ]),
      p.kind,
    ]
      .join(" ")
      .toLowerCase()
      .includes(search.trim().toLowerCase()),
  );
  const done = area.filter(reviewed).length;
  const next = pending.find((p) => p.id !== id);
  const metrics: [string, number, string][] = [
    ["Pending", pending.length, "Pending"],
    ["Matched", area.filter((p) => p.state === "Matched").length, "Matched"],
    [
      "Investigate",
      area.filter((p) => passes(p, "Investigate")).length,
      "Investigate",
    ],
    ["Reviewed", done, "Reviewed"],
  ];
  const first = pending.find((p) => passes(p, filter));
  return (
    <main className={"field-shell " + (panel ? "inspecting" : "")}>
      <FieldMap
        items={
          panel === "Detail" && current && !visible.includes(current)
            ? [current, ...visible]
            : visible
        }
        selected={panel === "Detail" ? current : undefined}
        onSelect={(p) => {
          if (!busy) focus(p, "Directory");
        }}
        token={data.mapToken}
      />
      <header className="topbar">
        <button
          disabled={busy}
          className="brand brand-button"
          onClick={() => {
            close();
            setFilter("All");
            setTerritory("");
          }}
        >
          <Navigation size={21} />
          <span>Bellhaven</span>
        </button>
        <div className="command-label">
          CONSTELLATION &nbsp; / &nbsp; SALES OPS
        </div>
        <div className="live-status">
          <Radio size={13} />
          {data.demo ? "PRACTICE" : data.connected ? "CONNECTED" : "SNAPSHOT"}
        </div>
        <button
          disabled={busy}
          className="avatar"
          onClick={() => open("Setup")}
          aria-label="Workspace details"
        >
          AS
        </button>
      </header>
      {!panel && (
        <>
          <div className="map-toolbar">
            <div className="territory-select">
              <span className="eyebrow">OPERATING AREA</span>
              <select
                aria-label="Choose territory"
                value={territory}
                onChange={(e) => setTerritory(e.target.value)}
              >
                <option value="">All four states</option>
                {Object.entries(territories).map(([k, v]) => (
                  <option value={k} key={k}>
                    {v}
                  </option>
                ))}
              </select>
            </div>
            <button
              className="toolbar-search"
              aria-label="Search facilities"
              onClick={() => open("Directory")}
            >
              <Search size={20} />
            </button>
            <button
              className="toolbar-search"
              aria-label="View history"
              onClick={() => open("History")}
            >
              <Activity size={20} />
            </button>
          </div>
          <div className="filter-row">
            {filters.map((k) => (
              <button
                key={k}
                aria-pressed={filter === k}
                className={filter === k ? "active" : ""}
                onClick={() => setFilter(k)}
              >
                {k}
              </button>
            ))}
          </div>
          <aside className="viewport-summary">
            <p className="eyebrow">
              {territories[territory] || "BELLHAVEN"}{" "}
              <span>{filter.toUpperCase()}</span>
            </p>
            <div className="visible-count">
              {visible.length}
              <span>{visible.length === 1 ? "record" : "records"}</span>
            </div>
            <div className="coverage-line">
              <span>{visible.filter((p) => p.site).length} listed</span>
              <span>{visible.filter((p) => !p.site).length} CRM only</span>
            </div>
            <div className="coverage-bar">
              <span
                style={{
                  width: (100 * visible.length) / (area.length || 1) + "%",
                }}
              />
            </div>
            <div className="legend">
              {[
                ["Pending", "#f4c277"],
                ["Transfer", "#bbabff"],
                ["Matched", "#72d4ba"],
                ["Investigate", "#ff9080"],
                ["Reviewed", "#9ec3e9"],
              ].map(([k, c]) => (
                <span key={k}>
                  <i style={{ background: c }} />
                  {k}
                </span>
              ))}
            </div>
          </aside>
          <div className="field-prompt">
            <span className="eyebrow">
              {first ? "NEXT FOR REVIEW" : "QUEUE CLEAR"}
            </span>
            <h1>{first ? place(first).city : "No pending changes"}</h1>
            <p>
              {first
                ? first.kind + " · " + place(first).name
                : "Check your filters or open the queue."}
            </p>
          </div>
          <div className="bottom-dock">
            <div className="metric-strip">
              {metrics.map(([label, value, key]) => (
                <button
                  key={label}
                  onClick={() => {
                    setFilter(key);
                    open("Directory");
                  }}
                >
                  <strong>{value}</strong>
                  <span>{label}</span>
                </button>
              ))}
            </div>
            <div className="primary-actions">
              <button className="checkin" onClick={() => open("Queue")}>
                <ClipboardList size={19} /> Queue
              </button>
              <button
                className="go-button"
                disabled={!first}
                onClick={() => first && focus(first)}
              >
                <ShieldCheck size={21} /> REVIEW <ArrowUpRight size={21} />
              </button>
            </div>
          </div>
        </>
      )}
      <nav className="bottom-nav" aria-label="Main navigation">
        {(
          [
            { label: "Map", icon: MapIcon, value: null },
            { label: "Queue", icon: ClipboardList, value: "Queue" },
            { label: "Directory", icon: Building2, value: "Directory" },
            { label: "History", icon: Activity, value: "History" },
            { label: "Setup", icon: Settings, value: "Setup" },
          ] as const
        ).map(({ label, icon: Icon, value }) => (
          <button
            key={label}
            disabled={busy}
            className={
              (panel === "Detail" ? origin : panel) === value ? "active" : ""
            }
            onClick={() => {
              if (value === "Directory") setFilter("All");
              open(value);
            }}
          >
            <Icon size={19} />
            <span>{label}</span>
          </button>
        ))}
      </nav>
      <div className="demo-corner">
        {data.demo ? "OFFLINE PRACTICE" : "CRM SANDBOX"}
        <span>{date(new Date(data.asOf * 1000))} · snapshot</span>
      </div>
      {panel && (
        <Sheet
          key={(current?.id || panel) + intent + (event?.state || "")}
          kicker={
            panel === "Detail"
              ? place(current!).city + " · " + place(current!).state
              : territories[territory] || "Bellhaven Senior Living"
          }
          title={
            panel === "Detail"
              ? place(current!).name
              : panel === "Queue"
                ? "Review queue"
                : panel
          }
          onClose={close}
        >
          {(panel === "Queue" || panel === "Directory") && (
            <>
              <label className="lookup">
                Search{" "}
                {panel === "Queue"
                  ? "pending proposals"
                  : filter.toLowerCase() + " records"}{" "}
                · {rows.length}
                <input
                  type="search"
                  placeholder="Facility, city, ZIP or account"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </label>
              {rows.map((p) => (
                <button
                  key={p.id}
                  className="entry"
                  onClick={() => focus(p, panel)}
                >
                  <i style={{ background: color(p) }} />
                  <span>
                    {place(p).name}
                    <small>
                      {place(p).city}, {place(p).state} · {p.kind}
                      {reviewed(p) ? " · " + p.state : ""}
                    </small>
                  </span>
                  <ChevronRight size={16} />
                </button>
              ))}
              {!rows.length && (
                <p className="muted">
                  No matching records. Clear the search or change the map
                  filters.
                </p>
              )}
            </>
          )}
          {panel === "Detail" && current && (
            <>
              <div className="detail-tools">
                <button
                  disabled={busy}
                  onClick={() => (intent ? setIntent("") : open(origin))}
                >
                  <ArrowLeft size={15} /> {intent ? "Back" : origin}
                </button>
                {!intent && next && origin === "Queue" && (
                  <button disabled={busy} onClick={() => focus(next)}>
                    Next <ChevronRight size={15} />
                  </button>
                )}
              </div>
              {event && (
                <div className="record result">
                  <b>
                    {event.state} · {date(new Date(event.at))}
                  </b>
                  <p>
                    {event.state === "Rejected"
                      ? "No CRM changes."
                      : event.state === "Applied"
                        ? data.demo
                          ? "Verified in practice data."
                          : "Verified by CRM read-back."
                        : "Inspect the CRM before retrying."}{" "}
                    {event.comment}
                  </p>
                  {event.created_id && <p>New account · {event.created_id}</p>}
                  {event.after &&
                    Object.keys(current.changes).map((k) => (
                      <p key={k}>
                        {labels[k]} · {String(event.after![k as keyof Account])}
                      </p>
                    ))}
                  {next && (
                    <button
                      className="secondary full"
                      onClick={() => focus(next)}
                    >
                      Next proposal <ChevronRight size={16} />
                    </button>
                  )}
                </div>
              )}
              {error && (
                <p role="alert" className="error">
                  {error}
                </p>
              )}
              {intent && !event && (
                <form onSubmit={decide} autoComplete="off">
                  <div className="notice">
                    {intent === "reject"
                      ? "Reject this proposal and suppress it on unchanged reruns. No CRM write."
                      : data.demo
                        ? "Apply this proposal to temporary practice data only."
                        : "Write this exact proposal to your Clipboard sandbox now. This cannot be undone from the app."}
                  </div>
                  {intent === "approve" && !data.connected && (
                    <label>
                      Workspace token · held in memory
                      <input
                        type="password"
                        autoComplete="off"
                        name="key"
                        required
                      />
                    </label>
                  )}
                  <label>
                    Decision note{" "}
                    {intent === "reject" || current.caution ? "" : "(optional)"}
                    <input
                      required={intent === "reject" || current.caution}
                      name="reason"
                      maxLength={400}
                      placeholder="What evidence informed your decision?"
                    />
                  </label>
                  <button
                    disabled={busy}
                    type="submit"
                    className={intent === "reject" ? "danger" : "primary"}
                  >
                    {busy
                      ? "Checking records…"
                      : intent === "reject"
                        ? "Confirm rejection"
                        : data.demo
                          ? "Confirm practice update"
                          : "Approve & write to CRM"}{" "}
                    <ShieldCheck size={18} />
                  </button>
                </form>
              )}
              <Evidence
                p={event ? { ...current, state: event.state } : current}
              />
              {!event && !intent && current.state === "Pending" && (
                <div className="decision">
                  <button
                    className="danger"
                    onClick={() => setIntent("reject")}
                  >
                    <X size={16} /> Reject
                  </button>
                  <button
                    className="primary"
                    onClick={() => setIntent("approve")}
                  >
                    <Check size={16} /> Approve
                  </button>
                </div>
              )}
            </>
          )}
          {panel === "History" && (
            <>
              {!data.history.length && (
                <p className="muted">
                  No decisions in this workspace yet. Review a proposal to see
                  its evidence and outcome here.
                </p>
              )}
              {data.history.map((d) => (
                <button
                  key={d.item.id}
                  className="entry"
                  onClick={() => focus(d.item, "History", d)}
                >
                  <Activity size={17} />
                  <span>
                    {place(d.item).name}
                    <small>
                      {d.state} · {d.item.kind} · {date(new Date(d.at))}
                    </small>
                  </span>
                  <ChevronRight size={16} />
                </button>
              ))}
            </>
          )}
          {panel === "Setup" && (
            <>
              <article className="record">
                <p className="eyebrow">
                  <Database size={15} />{" "}
                  {data.demo ? "Temporary practice data" : "Sandbox snapshot"}
                </p>
                <b>
                  {data.sites} listings · {data.accounts} CRM accounts
                </b>
                <p>
                  {date(new Date(data.asOf * 1000))}. The map uses approximate
                  ZIP centers. Matching uses the actual address and phone.
                </p>
                <button
                  className="secondary full"
                  onClick={() => location.reload()}
                >
                  Reload saved snapshot
                </button>
              </article>
              {error && (
                <p className="error" role="alert">
                  {error}
                </p>
              )}
              {!data.demo &&
                (data.connected ? (
                  <p className="verdict">
                    Connected. Every change still requires confirmation.
                  </p>
                ) : (
                  <form autoComplete="off" onSubmit={connect}>
                    <label>
                      Sandbox token · held in memory
                      <input
                        required
                        type="password"
                        autoComplete="off"
                        name="key"
                      />
                    </label>
                    <button className="primary full" disabled={busy}>
                      {busy ? "Checking accounts…" : "Connect sandbox"}{" "}
                      <ShieldCheck size={17} />
                    </button>
                  </form>
                ))}
              <p>
                {data.demo
                  ? "Practice changes disappear when the server stops."
                  : "For a fresh directory and CRM pull, run python3.12 daily.py. The scheduled job only reads. Approval rechecks the evidence and writes just the displayed change."}
              </p>
              <article className="record">
                <p className="eyebrow">
                  <AlertTriangle size={15} /> Billing rule
                </p>
                <p>
                  When revenue and outstanding AR are both positive, keep the
                  historical parent, create a successor and link it from the
                  original account.
                </p>
              </article>
              <p>
                Care labels map Memory Support to Memory Care and Short-Term
                Rehabilitation &amp; Nursing to Skilled Nursing. Multi-service
                listings retain all source labels.
              </p>
            </>
          )}
        </Sheet>
      )}
    </main>
  );
}
