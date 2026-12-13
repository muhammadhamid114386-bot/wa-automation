import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Switch } from "@/components/ui/switch";
import type { AIConfig } from "@/lib/aiSettings";
export default function AISettingsFields({value, onChange, disabled = false}: {value: AIConfig; onChange: (value: AIConfig) => void; disabled?: boolean}) {
  const patch = (change: Partial<AIConfig>) => onChange({...value, ...change});
  return <fieldset disabled={disabled} className="min-w-0 space-y-5 disabled:opacity-60">
    <div className="grid gap-4 sm:grid-cols-2"><div className="space-y-2"><Label htmlFor="ai-provider">AI provider</Label><select id="ai-provider" data-testid="ai-provider-input" value={value.provider} onChange={e => patch({provider:e.target.value, model:e.target.value === "gemini" ? "gemini-3-flash-preview" : "claude-opus-5"})} className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm"><option value="gemini">Gemini</option><option value="tabiai">TabiAI</option></select></div><div className="space-y-2"><Label htmlFor="ai-model">Model</Label><Input id="ai-model" data-testid="ai-model-input" value={value.model} onChange={e => patch({model:e.target.value})}/></div></div>
    <div className="space-y-2"><Label htmlFor="ai-personality">Assistant personality</Label><Input id="ai-personality" data-testid="ai-personality-input" value={value.personality} onChange={e => patch({personality:e.target.value})}/></div>
    <div className="space-y-2"><Label htmlFor="ai-language">Language and reply style</Label><Textarea id="ai-language" data-testid="ai-language-input" value={value.language_behavior} onChange={e => patch({language_behavior:e.target.value})}/></div>
    <div className="grid gap-3 sm:grid-cols-2">{([['upsell_enabled','Suggest extras'],['human_handoff_enabled','Allow human handoff']] as const).map(([key,label]) => <label key={key} className="flex items-center justify-between gap-3 rounded-xl border p-3 text-sm"><span>{label}</span><Switch checked={value[key]} onCheckedChange={checked => patch({[key]:checked})}/></label>)}</div>
    <div className="max-w-xs space-y-2"><Label htmlFor="ai-upsell">Maximum upsell attempts</Label><Input id="ai-upsell" type="number" min={0} max={5} value={value.max_upsell_attempts} onChange={e => patch({max_upsell_attempts:Number(e.target.value)})}/></div>
  </fieldset>;
}
