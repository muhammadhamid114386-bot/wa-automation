import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bike, Plus, Phone, Pencil } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { apiGet, apiPost, apiPut, ApiError, formatApiError } from "@/lib/api";
import type { Rider } from "@/lib/delivery";
import { useUnsavedChanges } from "@/lib/useUnsavedChanges";

const empty = { name: "", phone: "", vehicle: "Motorbike", plate: "", notes: "", active: true };
export default function Riders() {
  const query = useQuery({ queryKey: ["riders"], queryFn: () => apiGet<Rider[]>("/riders") });
  const [editing, setEditing] = useState<Rider | "new" | null>(null);
  const [form, setForm] = useState(empty);
  const [initial, setInitial] = useState(empty);
  const [search, setSearch] = useState("");
  const dirty = editing !== null && JSON.stringify(form) !== JSON.stringify(initial);
  useUnsavedChanges(dirty);
  const client = useQueryClient();
  const save = useMutation({ mutationFn: () => editing === "new" ? apiPost<Rider>("/riders", form) : apiPut<Rider>(`/riders/${(editing as Rider).id}`, form),
    onSuccess: () => { setEditing(null); void client.invalidateQueries({ queryKey: ["riders"] }); } });
  const open = (rider: Rider | "new") => { const value = rider === "new" ? { ...empty } : { name: rider.name, phone: rider.phone, vehicle: rider.vehicle, plate: rider.plate, notes: rider.notes, active: rider.active }; setInitial(value); setForm(value); save.reset(); setEditing(rider); };
  const close = () => { if (!save.isPending && (!dirty || window.confirm("Discard unsaved rider details?"))) setEditing(null); };
  const rows = (query.data || []).filter(r => `${r.name} ${r.phone} ${r.plate}`.toLowerCase().includes(search.toLowerCase()));
  return <div className="mx-auto max-w-6xl space-y-6" data-testid="riders-page">
    <div className="flex flex-wrap items-start justify-between gap-4"><div><p className="text-xs font-bold uppercase tracking-widest text-primary">Delivery team</p><h1 className="mt-2 font-heading text-3xl font-bold">Your riders</h1><p className="mt-2 max-w-xl text-sm text-muted-foreground">Manage your team and assign riders when dispatching orders. Customers see only the rider’s name and phone number.</p></div><Button data-testid="add-rider" onClick={() => open("new")} className="rounded-full"><Plus size={16}/> Add rider</Button></div>
    <div className="grid grid-cols-2 gap-4"><div className="rounded-2xl border bg-card p-5"><p className="text-sm text-muted-foreground">Active riders</p><p className="mt-1 text-3xl font-bold">{query.data?.filter(r => r.active).length ?? "—"}</p></div><div className="rounded-2xl border bg-card p-5"><p className="text-sm text-muted-foreground">Total team</p><p className="mt-1 text-3xl font-bold">{query.data?.length ?? "—"}</p></div></div>
    <Input aria-label="Search riders" value={search} onChange={e => setSearch(e.target.value)} placeholder="Search by name, phone or vehicle plate" className="max-w-md"/>
    {query.isLoading && <p role="status">Loading your riders…</p>}{query.error && <p role="alert">Could not load riders. <button className="underline" onClick={() => query.refetch()}>Retry</button></p>}
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{rows.map(r => <article key={r.id} className="min-w-0 rounded-2xl border bg-card p-5"><div className="flex items-center gap-3"><span className="rounded-xl bg-primary/10 p-3 text-primary"><Bike size={22}/></span><div className="min-w-0 flex-1"><h2 className="truncate font-bold">{r.name}</h2><span className={`text-xs ${r.active ? "text-emerald-700 dark:text-emerald-400" : "text-muted-foreground"}`}>{r.active ? "Active" : "Inactive"}</span></div><Button variant="ghost" size="icon" aria-label={`Edit ${r.name}`} onClick={() => open(r)}><Pencil size={16}/></Button></div><a href={`tel:+${r.phone}`} className="mt-4 flex items-center gap-2 text-sm"><Phone size={14}/> +{r.phone}</a><p className="mt-2 break-words text-sm text-muted-foreground">{r.vehicle || "Vehicle not specified"}{r.plate && ` · ${r.plate}`}</p>{r.notes && <p className="mt-4 whitespace-pre-wrap break-words rounded-lg bg-muted p-3 text-xs">{r.notes}</p>}</article>)}</div>
    {!query.isLoading && !query.error && !rows.length && <div className="rounded-2xl border border-dashed p-10 text-center text-muted-foreground">{search ? "No matching riders." : "Add your first rider to start assigning deliveries."}</div>}
    <Dialog open={editing !== null} onOpenChange={open => { if (!open) close(); }}><DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-xl"><DialogHeader><DialogTitle>{editing === "new" ? "Add delivery rider" : "Edit rider"}</DialogTitle><DialogDescription>Name and phone are shared with customers. Vehicle details and notes stay private to your restaurant.</DialogDescription></DialogHeader><form className="space-y-4" onSubmit={e => { e.preventDefault(); save.mutate(); }}>
      <div className="grid gap-4 sm:grid-cols-2"><label className="space-y-2 text-sm font-medium">Full name *<Input data-testid="rider-name" required minLength={2} maxLength={80} value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} disabled={save.isPending}/></label><label className="space-y-2 text-sm font-medium">Contact number *<Input data-testid="rider-phone" type="tel" required placeholder="03001234567" value={form.phone} onChange={e => setForm({ ...form, phone: e.target.value })} disabled={save.isPending}/></label><label className="space-y-2 text-sm font-medium">Vehicle<Input maxLength={60} value={form.vehicle} onChange={e => setForm({ ...form, vehicle: e.target.value })} disabled={save.isPending}/></label><label className="space-y-2 text-sm font-medium">Registration / plate<Input maxLength={30} value={form.plate} onChange={e => setForm({ ...form, plate: e.target.value })} disabled={save.isPending}/></label></div>
      <label className="block space-y-2 text-sm font-medium">Internal notes<textarea className="block min-h-24 w-full rounded-xl border bg-background p-3" maxLength={1000} placeholder="Shift timings, delivery areas or emergency contact" value={form.notes} onChange={e => setForm({ ...form, notes: e.target.value })} disabled={save.isPending}/></label>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.active} onChange={e => setForm({ ...form, active: e.target.checked })} disabled={save.isPending}/> Active — available for assignment</label><p className="text-xs text-muted-foreground">Deactivate riders who leave. Previous orders keep their assigned rider details.</p>
      {save.error && <p role="alert" className="text-sm text-destructive">{save.error instanceof ApiError ? formatApiError(save.error.body) : save.error.message}</p>}
      <div className="flex justify-end gap-2"><Button type="button" variant="outline" onClick={close} disabled={save.isPending}>Cancel</Button><Button type="submit" data-testid="save-rider" disabled={save.isPending}>{save.isPending ? "Saving…" : "Save rider"}</Button></div>
    </form></DialogContent></Dialog>
  </div>;
}
