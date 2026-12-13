import { Label } from "@/components/ui/label";
import PasswordField from "@/components/PasswordField";
import type { AIConfig } from "@/lib/aiSettings";
export default function AIKeyFields({value,onChange,disabled=false}:{value:AIConfig;onChange:(value:AIConfig)=>void;disabled?:boolean}) {
  return <fieldset disabled={disabled} className="min-w-0 space-y-4">
    <p className="text-sm text-muted-foreground">Restaurant provider: <strong className="text-foreground">{value.provider}</strong>. Provider, model and assistant behavior are managed from the restaurant panel.</p>
    {value.has_api_key && <div data-testid="saved-ai-key" role="status" className="rounded-xl border border-emerald-500/20 bg-emerald-500/5 p-3 text-sm"><p className="font-semibold text-emerald-700 dark:text-emerald-400">•••••••• — API key saved</p><p className="mt-1 text-xs text-muted-foreground">The saved key stays hidden. An empty replacement field does not delete it.</p></div>}
    {value.key_matches_provider === false && <p role="alert" className="text-sm text-amber-600">The restaurant changed its provider. Save a matching key below to resume AI replies.</p>}
    <div className="space-y-2"><Label htmlFor="ai-key">{value.has_api_key ? "Replace API key (optional)" : "Restaurant API key"}</Label><PasswordField id="ai-key" data-testid="ai-api-key-input" value={value.api_key || ""} disabled={value.remove_api_key} onChange={e=>onChange({...value,api_key:e.target.value})} placeholder={value.has_api_key ? "Leave blank to keep the saved key" : "Paste this restaurant's API key"}/></div>
    <p className="text-xs text-muted-foreground">Stored separately for this restaurant and used by its chat assistant. Saving does not test the external provider.</p>
    {value.has_api_key && <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!value.remove_api_key} onChange={e=>onChange({...value,remove_api_key:e.target.checked,api_key:""})}/>Remove saved key and pause AI replies</label>}
  </fieldset>;
}
