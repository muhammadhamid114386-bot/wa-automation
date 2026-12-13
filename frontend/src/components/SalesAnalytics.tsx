import { useId, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Area, Bar, CartesianGrid, Cell, ComposedChart, Line, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ArrowDownRight, ArrowUpRight, BarChart3, Download, RefreshCw, TrendingUp } from "lucide-react";
import { apiGet, type SalesMetric, type SalesReport } from "@/lib/api";
import { Button } from "@/components/ui/button";

const fmtMoney = (value: number, currency: string) => `${currency} ${value.toLocaleString("en-PK", { maximumFractionDigits: 2 })}`;
const colors = ["#2C614F", "#E69A45", "#7C83B5"];
const dateLabel = (value: string) => new Date(value + "T12:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short" });
const compact = (n: number) => Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 }).format(n);
const panel = "rounded-3xl border border-border/60 bg-card p-5 shadow-sm sm:p-6";

function Change({ metric }: { metric: SalesMetric }) {
  if (metric.change_pct === null) return <span className="text-xs text-muted-foreground">No previous activity to compare</span>;
  const positive = metric.change_pct >= 0;
  const Icon = positive ? ArrowUpRight : ArrowDownRight;
  return <span className={`inline-flex items-center gap-1 rounded-full px-2 py-1 text-xs font-semibold ${positive ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300" : "bg-orange-500/10 text-orange-700 dark:text-orange-300"}`}><Icon size={13} />{Math.abs(metric.change_pct)}% <span className="sr-only">{positive ? "increase" : "decrease"}</span></span>;
}

export default function SalesAnalytics() {
  const [days, setDays] = useState(30);
  const [scope, setScope] = useState("all");
  const [metric, setMetric] = useState<"sales" | "orders">("sales");
  const gradient = useId().replace(/:/g, "");
  const query = useQuery({ queryKey: ["analytics", "sales", days, scope], queryFn: () => apiGet<SalesReport>(`/analytics/sales?days=${days}&scope=${scope}`), refetchInterval: 60000 });
  const data = query.data;
  const hasOrders = !!data?.metrics.orders.value;
  const exportCsv = () => {
    if (!data) return;
    const rows = [["Date", `Order sales (${data.currency})`, "Orders", "Previous date", "Previous sales", "Previous orders"], ...data.series.map(d => [d.date, d.sales, d.orders, d.previous_date, d.previous_sales, d.previous_orders])];
    const csv = rows.map(row => row.map(cell => '"' + String(cell).replaceAll('"', '""') + '"').join(",")).join("\r\n");
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8;" }));
    const a = document.createElement("a"); a.href = url; a.download = `sales-${data.scope}-${data.start}-${data.end}.csv`; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  return <section data-testid="sales-analytics" className="space-y-5" aria-label="Sales analytics">
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div><div className="mb-2 flex items-center gap-2 text-xs font-bold uppercase tracking-[0.18em] text-[#2C614F] dark:text-emerald-300"><BarChart3 size={15} />Performance studio</div><h2 className="font-heading text-2xl font-bold sm:text-3xl">Every order. A clearer picture.</h2><p className="mt-2 text-sm text-muted-foreground">Track your sales, spot demand and see what sells best.</p></div>
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex rounded-full border border-border bg-card p-1" aria-label="Sales period">{[7, 30, 90].map(n => <button key={n} data-testid={`sales-range-${n}`} aria-pressed={days === n} onClick={() => setDays(n)} className={`rounded-full px-3 py-2 text-xs font-semibold transition-colors ${days === n ? "bg-[#2C614F] text-white shadow-sm" : "text-muted-foreground hover:bg-muted"}`}>{n} days</button>)}</div>
        <label className="sr-only" htmlFor="sales-scope">Orders included</label><select id="sales-scope" data-testid="sales-scope" value={scope} onChange={e => setScope(e.target.value)} className="min-h-10 rounded-full border border-border bg-card px-3 text-xs font-semibold"><option value="all">All orders (excl. cancelled)</option><option value="completed">Completed only</option></select>
        <Button variant="outline" size="icon" className="rounded-full" aria-label="Download daily sales CSV" onClick={exportCsv} disabled={!data}><Download size={16} /></Button>
      </div>
    </div>
    {query.isPending ? <div data-testid="sales-loading" role="status" className={panel}><div className="h-72 animate-pulse rounded-2xl bg-muted" /><p className="mt-3 text-sm text-muted-foreground">Preparing your sales overview…</p></div> : query.isError ? <div role="alert" className={panel}><p>Sales data could not be loaded.</p><p className="mt-1 text-sm text-muted-foreground">{query.error.message}</p><Button className="mt-4" variant="outline" onClick={() => void query.refetch()}><RefreshCw size={15} />Try again</Button></div> : data && <>
      <div className="grid gap-4 sm:grid-cols-3">
        <div className="relative overflow-hidden rounded-3xl bg-[#173E33] p-6 text-white shadow-sm"><div className="pointer-events-none absolute -right-6 -top-8 h-32 w-32 rounded-full border-[22px] border-white/5" /><p className="text-xs font-medium uppercase tracking-[0.16em] text-emerald-100/80">Order sales · {days} days</p><p data-testid="sales-total" className="mt-3 break-words font-heading text-3xl font-bold tabular-nums">{fmtMoney(data.metrics.sales.value, data.currency)}</p><p className="mt-3 text-xs text-emerald-100/80">{dateLabel(data.start)} – {dateLabel(data.end)}</p></div>
        {[{ label: "Orders", value: data.metrics.orders.value.toLocaleString(), m: data.metrics.orders, hint: "Orders in your selected view" }, { label: "Average order value", value: fmtMoney(data.metrics.aov.value, data.currency), m: data.metrics.aov, hint: "Order sales ÷ order count" }].map(card => <div key={card.label} className={panel}><p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">{card.label}</p><div className="mt-3 flex flex-wrap items-center gap-3"><p className="font-heading text-3xl font-bold tabular-nums">{card.value}</p><Change metric={card.m} /></div><p className="mt-3 text-xs text-muted-foreground">{card.hint}</p></div>)}
      </div>
      <div className={panel}>
        <div className="mb-6 flex flex-wrap items-start justify-between gap-4"><div><h3 className="font-heading text-lg font-bold">{metric === "sales" ? "Sales momentum" : "Daily order volume"}</h3><div className="mt-2 flex flex-wrap items-center gap-2"><Change metric={data.metrics[metric]} /><span className="text-xs text-muted-foreground">vs {dateLabel(data.previous_start)} – {dateLabel(data.previous_end)}</span></div></div><div className="flex gap-1 rounded-full bg-muted p-1">{(["sales", "orders"] as const).map(key => <button key={key} aria-pressed={metric === key} onClick={() => setMetric(key)} className={`rounded-full px-4 py-1.5 text-xs font-semibold capitalize ${metric === key ? "bg-card text-foreground shadow-sm" : "text-muted-foreground"}`}>{key}</button>)}</div></div>
        {!hasOrders && <div data-testid="sales-empty" className="mb-4 flex items-center gap-3 rounded-xl bg-muted/60 p-4"><TrendingUp className="shrink-0 text-muted-foreground" size={20} /><p className="text-sm text-muted-foreground">No orders in this period. New orders will appear as they arrive.</p></div>}
        <div className="h-64 min-w-0 sm:h-80" data-testid="sales-trend-chart" role="img" aria-label={`Daily ${metric} compared with the previous ${days} days. Exact values are in the daily breakdown below.`}>
          <ResponsiveContainer width="100%" height="100%" minWidth={0}>
            <ComposedChart data={data.series} margin={{ top: 10, right: 8, bottom: 0, left: 0 }} accessibilityLayer>
              <defs><linearGradient id={gradient} x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#3F8C70" stopOpacity={0.3} /><stop offset="100%" stopColor="#3F8C70" stopOpacity={0.01} /></linearGradient></defs>
              <CartesianGrid vertical={false} stroke="var(--border)" strokeDasharray="3 5" />
              <XAxis dataKey="date" tickFormatter={dateLabel} minTickGap={35} tick={{ fill: "var(--muted-foreground)", fontSize: 11 }} axisLine={false} tickLine={false} dy={8} />
              <YAxis width={52} tickFormatter={compact} allowDecimals={metric === "sales"} tick={{ fill: "var(--muted-foreground)", fontSize: 11 }} axisLine={false} tickLine={false} />
              <Tooltip content={({ active, payload }) => {
                if (!active || !payload?.length) return null;
                const d = payload[0].payload as SalesReport["series"][number];
                return <div className="rounded-xl border border-border bg-card p-3 text-sm shadow-xl"><p className="mb-2 font-semibold">{dateLabel(d.date)}</p><p>{metric === "sales" ? fmtMoney(d.sales, data.currency) : `${d.orders} orders`}</p><p className="mt-1 text-xs text-muted-foreground">{dateLabel(d.previous_date)}: {metric === "sales" ? fmtMoney(d.previous_sales, data.currency) : `${d.previous_orders} orders`}</p></div>;
              }} />
              {metric === "sales" ? <Area type="linear" dataKey="sales" fill={`url(#${gradient})`} stroke="#3F8C70" strokeWidth={3} isAnimationActive={false} /> : <Bar dataKey="orders" fill="#3F8C70" radius={[4, 4, 0, 0]} maxBarSize={24} isAnimationActive={false} />}
              <Line type="linear" dataKey={metric === "sales" ? "previous_sales" : "previous_orders"} stroke="#B3AA9B" strokeWidth={2} strokeDasharray="5 5" dot={false} isAnimationActive={false} />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
        <div className="mt-5 flex flex-wrap justify-between gap-3 text-xs text-muted-foreground"><div className="flex gap-5"><span className="flex items-center gap-2"><span className="h-2 w-2 rounded-full bg-[#3F8C70]" />Selected period</span><span className="flex items-center gap-2"><span className="w-4 border-t-2 border-dashed border-[#B3AA9B]" />Previous period</span></div><span>{metric === "sales" ? `Order value · ${data.currency}` : "Number of orders"} · {data.timezone}</span></div>
      </div>
      <div className="grid gap-5 lg:grid-cols-[1.25fr_1fr]">
        <div className={panel} data-testid="sales-top-items"><div className="mb-5 flex items-start justify-between gap-2"><div><h3 className="font-heading text-lg font-bold">Menu stars</h3><p className="mt-1 text-xs text-muted-foreground">Top 5 by item sales · delivery fees excluded</p></div><span className="rounded-full bg-amber-500/10 px-3 py-1 text-xs font-semibold text-amber-700 dark:text-amber-300">Best sellers</span></div><div className="space-y-5">{data.top_items.map((item, i) => <div key={`${item.id}-${i}`}><div className="mb-2 flex items-start justify-between gap-3"><div className="flex min-w-0 items-start gap-3"><span className="mt-0.5 font-mono text-xs text-muted-foreground">0{i + 1}</span><div><p className="break-words text-sm font-semibold">{item.name}</p><p className="mt-0.5 text-xs text-muted-foreground">{item.qty.toLocaleString()} sold</p></div></div><span className="shrink-0 text-sm font-semibold tabular-nums">{fmtMoney(item.sales, data.currency)}</span></div><div className="ml-7 h-2 overflow-hidden rounded-full bg-muted"><div className="h-full rounded-full" style={{ width: `${data.top_items[0].sales ? item.sales / data.top_items[0].sales * 100 : 0}%`, background: i === 0 ? "#2C614F" : "#86AC99" }} /></div></div>)}{!data.top_items.length && <p className="py-12 text-center text-sm text-muted-foreground">Your best-selling dishes will appear here.</p>}</div></div>
        <div className={panel} data-testid="sales-order-mix"><h3 className="font-heading text-lg font-bold">How customers order</h3><p className="mt-1 text-xs text-muted-foreground">Share of order count in this period</p><div className="relative mx-auto mt-2 h-48 max-w-72"><div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center"><span className="font-heading text-3xl font-bold">{data.metrics.orders.value.toLocaleString()}</span><span className="text-xs text-muted-foreground">orders</span></div><ResponsiveContainer width="100%" height="100%"><PieChart><Pie data={hasOrders ? data.mix : [{ type: "No orders", orders: 1 }]} dataKey="orders" nameKey="type" innerRadius={64} outerRadius={85} paddingAngle={hasOrders ? 4 : 0} stroke="none" isAnimationActive={false}>{(hasOrders ? data.mix : [{}]).map((_, i) => <Cell key={i} fill={hasOrders ? colors[i % colors.length] : "var(--muted)"} />)}</Pie>{hasOrders && <Tooltip content={({ active, payload }) => active && payload?.length ? <div className="rounded-xl border bg-card p-3 text-sm shadow-lg">{String(payload[0].name)}: {payload[0].value} orders</div> : null} />}</PieChart></ResponsiveContainer></div><div className="space-y-3">{data.mix.map((m, i) => <div key={m.type} className="flex justify-between gap-3 text-sm"><span className="flex items-center gap-2 capitalize"><span className="h-2.5 w-2.5 rounded-full" style={{ background: colors[i % colors.length] }} />{m.type}</span><span className="text-right"><strong>{Math.round(m.orders / data.metrics.orders.value * 100)}%</strong><span className="ml-2 text-xs text-muted-foreground">{m.orders} orders</span></span></div>)}</div></div>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground"><p>Order values include delivery fees; cancellations excluded. This is order sales, not collected payments or profit.</p><span>{query.isFetching ? "Refreshing…" : "Updates automatically"}</span></div>
      <details className="rounded-2xl border border-border/60 bg-card"><summary className="cursor-pointer px-5 py-4 text-sm font-semibold">Daily breakdown & comparison details</summary><p className="px-5 pb-3 text-xs text-muted-foreground">Today is partial. The previous period ends at the same local time. Amendments update the original order date. Zero days are included.</p><div className="max-h-80 overflow-auto px-5 pb-4"><table className="w-full text-left text-xs"><caption className="sr-only">Daily sales in {data.currency}, orders and previous-period sales</caption><thead><tr className="border-b"><th className="py-3">Date</th><th className="px-3 text-right">Sales</th><th className="px-3 text-right">Orders</th><th className="text-right">Previous sales</th></tr></thead><tbody>{data.series.map(row => <tr key={row.date} className="border-b border-border/40"><th className="whitespace-nowrap py-3 font-normal">{dateLabel(row.date)}</th><td className="px-3 text-right tabular-nums">{fmtMoney(row.sales, data.currency)}</td><td className="px-3 text-right">{row.orders}</td><td className="text-right tabular-nums">{fmtMoney(row.previous_sales, data.currency)}</td></tr>)}</tbody></table></div></details>
    </>}
  </section>;
}
