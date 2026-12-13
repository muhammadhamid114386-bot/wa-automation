import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { toast } from "sonner";
import { apiGet, apiPut, ApiError, formatApiError } from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import AIKeyFields from "./AIKeyFields";
import { type AIConfig } from "@/lib/aiSettings";
export default function AdminAISettings({restaurantId, onDirtyChange}: {restaurantId:string; onDirtyChange:(dirty:boolean) => void}) {
  const client = useQueryClient();
  const key = ["admin-ai-settings", restaurantId];
  const path = `/admin/restaurants/${restaurantId}/ai-settings`;
  const query = useQuery({queryKey:key, queryFn:() => apiGet<AIConfig>(path)});
  const [draft, setDraft] = useState<AIConfig | null>(null);
  const dirty = draft !== null;
  const value = draft || query.data;
  useEffect(() => {onDirtyChange(dirty); return () => onDirtyChange(false);}, [dirty, onDirtyChange]);
  const save = useMutation({mutationFn:() => apiPut<AIConfig>(path, {api_key:value?.api_key?.trim() || undefined, remove_api_key:!!value?.remove_api_key}), onSuccess:data => {client.setQueryData(key,data); setDraft(null); toast.success("Restaurant API key saved");}});
  return <Card id="ai-settings" data-testid="admin-ai-settings-card" className="scroll-mt-6 border-emerald-500/20"><CardHeader><div className="flex flex-wrap items-center justify-between gap-3"><CardTitle className="flex items-center gap-2 font-heading"><Sparkles size={19} className="text-emerald-600"/> Restaurant API key</CardTitle><span className={`rounded-full px-3 py-1 text-xs font-semibold ${query.data?.has_api_key ? "bg-emerald-500/10 text-emerald-600" : "bg-amber-500/10 text-amber-600"}`}>{query.data?.has_api_key ? "API key saved" : "API key needed"}</span></div><p className="text-sm text-muted-foreground">Only API keys are managed here. The restaurant manages all other AI settings.</p></CardHeader><CardContent className="space-y-5">
    {query.isPending ? <p role="status">Loading AI settings…</p> : query.isError && !value ? <div role="alert">Could not load AI settings. <button onClick={() => void query.refetch()} className="underline">Try again</button></div> : value && <><AIKeyFields value={value} onChange={setDraft} disabled={save.isPending}/>{save.isError && <p role="alert" className="text-sm text-rose-600">{save.error instanceof ApiError ? formatApiError(save.error.body) : "Could not save. Please try again."}</p>}<div className="flex flex-wrap items-center gap-3"><Button data-testid="save-ai-settings-button" disabled={!dirty || save.isPending} onClick={() => save.mutate()}>{save.isPending ? "Saving…" : "Save API key"}</Button><Button variant="outline" disabled={!dirty || save.isPending} onClick={() => setDraft(null)}>Discard changes</Button>{dirty && <span className="text-xs text-muted-foreground">Unsaved changes</span>}</div></>}
  </CardContent></Card>;
}
