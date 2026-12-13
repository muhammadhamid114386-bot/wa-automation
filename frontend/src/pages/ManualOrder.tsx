import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ClipboardPen, Plus, Trash2 } from "lucide-react";
import { apiGet, apiPost, apiPut, ApiError, formatApiError, fmtMoney, type MenuResponse, type Order } from "@/lib/api";
import { useUnsavedChanges } from "@/lib/useUnsavedChanges";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";

interface Line { item_id: string; qty: number; variant: string | null; addons: string[]; existing_line?: number }
interface Draft { request_id: string; customer_name: string; customer_phone: string; order_type: "delivery" | "pickup"; address: string; notes: string; items: Line[]; revision: number; reason: string }
const editable = new Set(["New", "Confirmed", "Preparing", "Ready"]);
const errorText = (error: Error | null) => error instanceof ApiError ? formatApiError(error.body) : error?.message;
const box = "space-y-5 rounded-2xl border border-border/60 bg-card p-5 sm:p-6";

export default function ManualOrder() {
  const { id } = useParams();
  const menu = useQuery({ queryKey: ["menu"], queryFn: () => apiGet<MenuResponse>("/menu") });
  const order = useQuery({ queryKey: ["order", id], queryFn: () => apiGet<Order>(`/orders/${id}`), enabled: !!id });
  if (menu.isPending || (id && order.isPending)) return <p role="status">Loading order editor…</p>;
  if (menu.error || order.error) return <div role="alert"><p>{errorText(menu.error || order.error)}</p><Link to="/orders">Back to orders</Link></div>;
  if (order.data && !editable.has(order.data.status)) return <div role="alert"><p>Dispatched and closed orders cannot be edited.</p><Link to={`/orders/${id}`}>View order</Link></div>;
  return <Editor key={id || "new"} existing={order.data} menu={menu.data!} />;
}

function Editor({ existing, menu }: { existing?: Order; menu: MenuResponse }) {
  const navigate = useNavigate();
  const client = useQueryClient();
  const [draft, setDraft] = useState<Draft>(() => ({
    request_id: crypto.randomUUID(), customer_name: existing?.customer_name || "", customer_phone: existing?.customer_phone || "",
    order_type: existing?.order_type === "delivery" ? "delivery" : "pickup", address: existing?.address || "", notes: existing?.notes || "",
    items: existing?.items.map((i, index) => ({ item_id: i.item_id, qty: i.qty, variant: i.variant || null, addons: i.addons || [], existing_line: index })) || [],
    revision: existing?.revision || 0, reason: "",
  }));
  const [dirty, setDirty] = useState(false);
  const [quote, setQuote] = useState<Order | null>(null);
  const [saved, setSaved] = useState<Order | null>(null);
  const [search, setSearch] = useState("");
  const [itemId, setItemId] = useState("");
  const [variant, setVariant] = useState("");
  const [addons, setAddons] = useState<string[]>([]);
  const [qty, setQty] = useState(1);
  useUnsavedChanges(dirty && !saved);
  useEffect(() => { if (saved) navigate(`/orders/${saved.id}`); }, [saved, navigate]);
  const update = (patch: Partial<Draft>) => { setDraft(d => ({ ...d, ...patch })); setDirty(true); setQuote(null); };
  const preview = useMutation({ mutationFn: () => apiPost<Order>(existing ? `/orders/${existing.id}/edit-preview` : "/orders/manual/preview", draft), onSuccess: setQuote });
  const save = useMutation({
    mutationFn: () => existing ? apiPut<Order>(`/orders/${existing.id}/details`, { ...draft, expected_total: quote?.total }) : apiPost<Order>("/orders/manual", { ...draft, expected_total: quote?.total }),
    onSuccess: result => { client.setQueryData(["order", result.id], result); for (const key of ["orders", "analytics", "customers", "customer"]) void client.invalidateQueries({ queryKey: [key] }); setSaved(result); },
  });
  const busy = preview.isPending || save.isPending || !!saved;
  const selected = menu.items.find(i => i.id === itemId);
  const available = menu.items.filter(i => i.available && i.name.toLowerCase().includes(search.toLowerCase()));
  const add = () => {
    if (!selected) return;
    update({ items: [...draft.items, { item_id: selected.id, qty, variant: variant || null, addons }] });
    setItemId(""); setVariant(""); setAddons([]); setQty(1);
  };
  const label = (line: Line) => line.existing_line !== undefined ? existing!.items[line.existing_line].name : (menu.items.find(i => i.id === line.item_id)?.name || "Item") + (line.variant ? ` (${line.variant})` : "") + (line.addons.length ? ` + ${line.addons.join(", ")}` : "");
  return <div data-testid="manual-order-editor" className="mx-auto max-w-6xl space-y-6">
    <Link to={existing ? `/orders/${existing.id}` : "/orders"} className="inline-flex items-center gap-2 text-sm text-muted-foreground"><ArrowLeft size={16} />Back to orders</Link>
    <div><p className="text-xs font-bold uppercase tracking-[0.2em] text-primary">Staff order desk</p><h1 className="mt-2 font-heading text-3xl font-bold">{existing ? `Edit order #${existing.order_number}` : "Create a manual order"}</h1><p className="mt-2 text-sm text-muted-foreground">{existing ? "Update the receipt before dispatch. Changes are recorded with your reason." : "Take a walk-in, pickup or phone order. Review the receipt before placing it."}</p></div>
    <fieldset disabled={busy} className="grid min-w-0 gap-6 lg:grid-cols-[1.3fr_1fr]">
      <div className="min-w-0 space-y-6">
        <section className={box}><h2 className="font-heading text-lg font-bold">Customer & fulfilment</h2>
          <div className="grid gap-4 sm:grid-cols-2"><label className="space-y-2 text-sm font-medium">Customer name<Input data-testid="manual-name" maxLength={100} value={draft.customer_name} onChange={e => update({ customer_name: e.target.value })} placeholder="Customer or walk-in name" /></label><label className="space-y-2 text-sm font-medium">Phone {draft.order_type === "pickup" ? "(optional)" : "(required)"}<Input data-testid="manual-phone" type="tel" value={draft.customer_phone} readOnly={!!existing} onChange={e => update({ customer_phone: e.target.value })} placeholder="923001234567" /><span className="text-xs font-normal text-muted-foreground">{existing ? "Customer identity is kept with this order." : "Include country code for phone orders."}</span></label></div>
          <label className="block space-y-2 text-sm font-medium">Order type<select data-testid="manual-type" value={draft.order_type} onChange={e => update({ order_type: e.target.value as Draft["order_type"] })} className="block w-full rounded-lg border bg-card p-2.5"><option value="pickup">Pickup / walk-in collection</option><option value="delivery" disabled={!!existing && !existing.customer_phone}>Delivery</option></select></label>
          {draft.order_type === "delivery" && <label className="block space-y-2 text-sm font-medium">Delivery address<Textarea data-testid="manual-address" maxLength={500} value={draft.address} onChange={e => update({ address: e.target.value })} placeholder="House, street and delivery area" /></label>}
          <label className="block space-y-2 text-sm font-medium">Kitchen / handling notes<Textarea data-testid="manual-notes" maxLength={1000} value={draft.notes} onChange={e => update({ notes: e.target.value })} placeholder="For example: no onions, pack sauces separately" /></label>
        </section>
        <section className={box}><h2 className="font-heading text-lg font-bold">Add from your menu</h2>
          <Input aria-label="Search menu" value={search} onChange={e => setSearch(e.target.value)} placeholder="Search dishes…" />
          <label className="block space-y-2 text-sm font-medium">Menu item<select data-testid="manual-item" value={itemId} onChange={e => { setItemId(e.target.value); setVariant(""); setAddons([]); }} className="block w-full min-w-0 rounded-lg border bg-card p-2.5"><option value="">Choose an available item</option>{available.map(i => <option key={i.id} value={i.id}>{i.name}</option>)}</select></label>
          {selected && <div className="space-y-4 rounded-xl bg-muted/50 p-4">
            {!!selected.variants?.length && <label className="block space-y-2 text-sm">Variant<select data-testid="manual-variant" value={variant} onChange={e => setVariant(e.target.value)} className="block w-full rounded-lg border bg-card p-2"><option value="">Choose size / variant</option>{selected.variants.map(v => <option key={v.name} value={v.name}>{v.name} · {v.price}</option>)}</select></label>}
            {!!selected.addons?.length && <div className="space-y-2"><p className="text-sm font-medium">Add-ons</p>{selected.addons.map(a => <label key={a.name} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={addons.includes(a.name)} onChange={e => setAddons(e.target.checked ? [...addons, a.name] : addons.filter(n => n !== a.name))} />{a.name} (+{a.price})</label>)}</div>}
            <label className="block space-y-2 text-sm">Quantity<Input data-testid="manual-add-qty" className="max-w-24" type="number" min={1} max={99} value={qty} onChange={e => setQty(Number(e.target.value))} /></label>
            <Button data-testid="manual-add-item" type="button" onClick={add} disabled={draft.items.length >= 50 || !Number.isInteger(qty) || qty < 1 || qty > 99 || (!!selected.variants?.length && !variant)}><Plus size={16} />Add to order</Button>
          </div>}
          {!available.length && <p className="text-sm text-muted-foreground">No available dishes match. Check your menu or search.</p>}
        </section>
      </div>
      <section className={box + " h-fit min-w-0"}><div className="flex items-center gap-2"><ClipboardPen size={20} className="text-primary" /><h2 className="font-heading text-lg font-bold">Order receipt</h2></div>
        {!draft.items.length && <p className="rounded-xl border border-dashed p-6 text-center text-sm text-muted-foreground">Add your first item to start the order.</p>}
        <div className="space-y-4">{draft.items.map((line, i) => <div key={i} className="space-y-2 border-b pb-4"><p className="break-words text-sm font-semibold">{label(line)}</p><div className="flex items-center justify-between gap-3"><label className="flex items-center gap-2 text-xs text-muted-foreground">Qty<Input aria-label={`Quantity for line ${i + 1}`} type="number" min={1} max={99} className="w-20" value={line.qty} onChange={e => update({ items: draft.items.map((v, index) => index === i ? { ...v, qty: Number(e.target.value) } : v) })} /></label><Button aria-label={`Remove line ${i + 1}`} type="button" size="icon" variant="ghost" onClick={() => update({ items: draft.items.filter((_, index) => index !== i) })}><Trash2 size={15} /></Button></div>{quote?.items[i] && <p className="text-right text-sm tabular-nums">{fmtMoney(quote.items[i].line_total, quote.currency)}</p>}</div>)}</div>
        {existing && <label className="block space-y-2 text-sm font-medium">Reason for change<Textarea data-testid="manual-reason" maxLength={300} value={draft.reason} onChange={e => update({ reason: e.target.value })} placeholder="Required: e.g. customer requested two extra drinks" /></label>}
        {quote && <div data-testid="manual-quote" className="space-y-3 rounded-xl bg-muted/60 p-4 text-sm"><div className="flex justify-between"><span>Subtotal</span><strong>{fmtMoney(quote.subtotal, quote.currency)}</strong></div><div className="flex justify-between"><span>Delivery {quote.delivery_zone && `· ${quote.delivery_zone}`}</span><strong>{fmtMoney(quote.delivery_fee, quote.currency)}</strong></div><div className="flex justify-between border-t pt-3 text-lg"><span>Total</span><strong>{fmtMoney(quote.total, quote.currency)}</strong></div><p className="text-xs text-muted-foreground">Menu prices and delivery rules verified. ETA {quote.eta_min}–{quote.eta_max} min.</p></div>}
        {(preview.error || save.error) && <p role="alert" className="rounded-lg bg-red-500/10 p-3 text-sm text-red-700 dark:text-red-300">{errorText(save.error || preview.error)}</p>}
        <Button data-testid="manual-review" variant="outline" className="w-full" disabled={busy || !draft.items.length || !draft.customer_name.trim() || (!!existing && !draft.reason.trim())} onClick={() => preview.mutate()}>{preview.isPending ? "Checking prices…" : "Review & calculate total"}</Button>
        {quote && <Button data-testid="manual-save" className="w-full" disabled={busy} onClick={() => save.mutate()}>{save.isPending ? "Saving…" : existing ? "Confirm changes" : "Place manual order"}</Button>}
        <p className="text-xs leading-relaxed text-muted-foreground">{existing ? "Existing receipt prices stay the same. Newly added items use current menu prices." : "The order starts as New. Confirm it on the order board when the kitchen accepts it. Manual orders do not send automatic WhatsApp messages."}</p>
      </section>
    </fieldset>
  </div>;
}
