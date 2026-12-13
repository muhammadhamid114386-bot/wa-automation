import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Link } from "react-router-dom";
import AISettingsFields from "@/components/AISettingsFields";
import { aiPayload, type AIConfig } from "@/lib/aiSettings";
import { apiGet, apiPut, apiPost, ApiError, formatApiError } from "@/lib/api";
import { useUnsavedChanges } from "@/lib/useUnsavedChanges";
import { Button } from "@/components/ui/button";
export default function AISettings() {
 const client=useQueryClient();
 const query=useQuery({queryKey:["ai-settings"],queryFn:()=>apiGet<AIConfig>("/restaurant/ai-settings")});
 const [draft,setDraft]=useState<AIConfig|null>(null);
 const value=draft || query.data;
 useUnsavedChanges(draft!==null);
 const test=useMutation({mutationFn:()=>apiPost<{ok:boolean;detail:string}>("/restaurant/ai-settings/test")});
 const save=useMutation({mutationFn:()=>apiPut<AIConfig>("/restaurant/ai-settings",aiPayload(value!)),onSuccess:data=>{client.setQueryData(["ai-settings"],data);setDraft(null);toast.success("AI settings saved — used from the next chat message");}});
 if(!value) return <div role={query.isError ? "alert" : "status"}>{query.isError ? <>Could not load AI settings. <button onClick={()=>void query.refetch()}>Try again</button></> : "Loading AI settings…"}</div>;
 return <section className="mx-auto max-w-3xl space-y-6" data-testid="ai-settings-page"><div><h1 className="font-heading text-3xl font-bold">AI settings</h1><p className="mt-2 text-sm text-muted-foreground">Choose how your assistant responds. Changes apply to the next message in live chat and the test simulator.</p></div>
 <div className="rounded-xl border bg-card p-4 text-sm"><strong>{value.has_api_key && value.key_matches_provider !== false ? "API key configured by admin" : "Admin API key setup needed"}</strong><p className="mt-1 text-muted-foreground">Your admin manages the key. If you change providers, ask your admin to save the matching key.</p></div>
 <div className="space-y-5 rounded-2xl border bg-card p-5"><AISettingsFields value={value} onChange={setDraft} disabled={save.isPending}/>{save.isError && <p role="alert" className="text-sm text-rose-600">{save.error instanceof ApiError ? formatApiError(save.error.body) : "Could not save settings."}</p>}<div className="flex flex-wrap gap-3"><Button variant="outline" disabled={!!draft || test.isPending || save.isPending} onClick={()=>test.mutate()}>{test.isPending ? "Checking connection…" : "Test saved connection"}</Button><Button data-testid="save-ai-settings-button" disabled={!draft || save.isPending || !value.model.trim()} onClick={()=>save.mutate()}>{save.isPending ? "Saving…" : "Save AI settings"}</Button><Button variant="outline" disabled={!draft || save.isPending} onClick={()=>setDraft(null)}>Discard changes</Button><Link to="/whatsapp" className="self-center text-sm font-medium text-primary underline">Open test simulator</Link></div>{draft && <p className="text-xs text-muted-foreground">Save changes before testing the connection.</p>}{test.data && <p role="status" className={test.data.ok ? "text-sm text-emerald-600" : "text-sm text-rose-600"}>{test.data.ok ? "AI connected successfully." : test.data.detail}</p>}{test.isError && <p role="alert" className="text-sm text-rose-600">Connection test failed. Please retry.</p>}</div></section>;
}
