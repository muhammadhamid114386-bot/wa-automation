import { Bike, Star } from "lucide-react";
import type { Order } from "@/lib/api";
import { jobLabel } from "@/lib/delivery";

export default function OrderDelivery({ order }: { order: Order }) {
  if (!order.rider && !order.feedback_request) return null;
  return <section data-testid="order-delivery" className="space-y-3 rounded-2xl border bg-card p-4 text-sm">
    {order.rider && <><h2 className="flex items-center gap-2 font-bold"><Bike size={18}/> Delivery rider</h2><div className="flex flex-wrap justify-between gap-2"><span>{order.rider.name}</span><a className="font-medium text-primary" href={`tel:+${order.rider.phone}`}>+{order.rider.phone}</a></div><p className="text-xs text-muted-foreground">Customer notification: {jobLabel(order.rider_notification?.state || "pending")}</p>{order.rider_notification?.reason && <p className="text-xs text-amber-700 dark:text-amber-400">{order.rider_notification.reason}</p>}</>}
    {order.feedback_request && <div className="border-t pt-3"><p className="flex items-center gap-2 font-semibold"><Star size={16}/> {order.feedback ? `${order.feedback.rating}/5 customer rating` : jobLabel(order.feedback_request.state)}</p>{order.feedback?.comment && <p className="mt-2 whitespace-pre-wrap break-words">{order.feedback.comment}</p>}{order.feedback_request.state === "scheduled" && order.feedback_request.due_at && <p className="mt-1 text-xs text-muted-foreground">Feedback request due {new Date(order.feedback_request.due_at).toLocaleString("en-PK")}</p>}{order.feedback_request.reason && <p className="mt-1 text-xs text-muted-foreground">{order.feedback_request.reason}</p>}</div>}
  </section>;
}
