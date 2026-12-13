import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bike } from "lucide-react";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { apiGet, apiPatch, ApiError, formatApiError, type Order } from "@/lib/api";
import type { Rider } from "@/lib/delivery";

export default function DispatchDialog({ order, onClose }: { order: Order; onClose: () => void }) {
  const [riderId, setRiderId] = useState("");
  const client = useQueryClient();
  const riders = useQuery({ queryKey: ["riders"], queryFn: () => apiGet<Rider[]>("/riders") });
  const active = (riders.data || []).filter(r => r.active);
  const selected = active.find(r => r.id === riderId);
  const send = useMutation({ mutationFn: () => apiPatch<Order>(`/orders/${order.id}/status`, { status: "Out for Delivery", rider_id: riderId }),
    onSuccess: () => { for (const key of ["orders", "order", "analytics", "feedback"]) void client.invalidateQueries({ queryKey: [key] }); onClose(); } });
  return <Dialog open onOpenChange={open => { if (!open && !send.isPending) onClose(); }}><DialogContent data-testid="dispatch-dialog" className="sm:max-w-lg">
    <DialogHeader><DialogTitle className="flex items-center gap-2"><Bike size={22}/> Dispatch order #{order.order_number}</DialogTitle><DialogDescription>Select the rider taking this delivery. Only their name and contact number will be sent to the customer.</DialogDescription></DialogHeader>
    {riders.isLoading ? <p role="status">Loading riders…</p> : riders.error ? <div role="alert">Could not load riders. <button onClick={() => riders.refetch()} className="underline">Retry</button></div> : <>
      <label className="space-y-2 text-sm font-semibold">Delivery rider<select data-testid="dispatch-rider" className="mt-2 block w-full rounded-xl border bg-background p-3" value={riderId} onChange={e => setRiderId(e.target.value)} disabled={send.isPending}><option value="">Select a rider</option>{active.map(r => <option key={r.id} value={r.id}>{r.name} · +{r.phone}</option>)}</select></label>
      {!active.length && <p className="text-sm text-muted-foreground">No active riders. <Link className="font-semibold text-primary underline" to="/riders">Add a rider first</Link>.</p>}
      {selected && <div data-testid="rider-message-preview" className="rounded-xl bg-emerald-500/10 p-4 text-sm"><p className="mb-2 text-xs font-bold uppercase tracking-wider text-muted-foreground">Customer message</p><p>Order #{order.order_number} is out for delivery! 🛵</p><p>Rider: {selected.name}</p><p>Contact: +{selected.phone}</p></div>}
      <p className="text-xs text-muted-foreground">A matching WhatsApp chat is required. Simulator orders stay in the test chat. You can track sending status on the order.</p>
    </>}
    {send.error && <p role="alert" className="text-sm text-destructive">{send.error instanceof ApiError ? formatApiError(send.error.body) : send.error.message}</p>}
    <div className="flex justify-end gap-2"><Button variant="outline" disabled={send.isPending} onClick={onClose}>Back</Button><Button data-testid="confirm-dispatch" disabled={!selected || send.isPending} onClick={() => send.mutate()}>{send.isPending ? "Dispatching…" : "Assign rider & dispatch"}</Button></div>
  </DialogContent></Dialog>;
}
