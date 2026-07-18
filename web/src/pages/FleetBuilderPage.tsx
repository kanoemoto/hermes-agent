import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Button } from "@nous-research/ui/ui/components/button";
import { Card, CardContent } from "@nous-research/ui/ui/components/card";
import { Input } from "@nous-research/ui/ui/components/input";
import { Label } from "@nous-research/ui/ui/components/label";
import { H2 } from "@nous-research/ui/ui/components/typography/h2";
import { api } from "@/lib/api";
import {
  validateAgentDraft,
  type CreateFleetAgent,
  type FleetTemplate,
} from "@/lib/fleet";

const STEPS = ["Template", "Identity", "Model & Auth", "Permissions", "Resources", "Review"];

const defaults: Record<FleetTemplate, Pick<CreateFleetAgent, "memory_mb" | "mounts">> = {
  general: { memory_mb: 1024, mounts: { "/vault": "ro", "/workspace": "rw" } },
  "wiki-writer": { memory_mb: 1536, mounts: { "/vault": "rw", "/brain-agent": "rw" } },
  "read-only-researcher": { memory_mb: 1024, mounts: { "/vault": "ro", "/workspace": "ro", "/brain-agent": "ro" } },
};

export default function FleetBuilderPage() {
  const navigate = useNavigate();
  const [step, setStep] = useState(0);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [draft, setDraft] = useState<CreateFleetAgent>({
    id: "",
    name: "",
    template: "general",
    telegram_token: "",
    credential_policy: "shared",
    provider: "openai-codex",
    model: "gpt-5.4",
    mounts: defaults.general.mounts,
    cpu_limit: 1,
    memory_mb: defaults.general.memory_mb,
  });
  const errors = useMemo(() => validateAgentDraft(draft), [draft]);

  const chooseTemplate = (template: FleetTemplate) => {
    setDraft((current) => ({ ...current, template, ...defaults[template] }));
  };
  const create = async () => {
    if (errors.length) {
      setError(errors.join(". "));
      return;
    }
    setCreating(true);
    try {
      const agent = await api.createFleetAgent(draft);
      navigate(`/fleet/${agent.id}`);
    } catch (e) {
      setError(String(e));
      setCreating(false);
    }
  };

  return (
    <div className="mx-auto w-full max-w-4xl space-y-6 p-4">
      <div className="flex items-center justify-between">
        <div><H2>New Fleet agent</H2><p className="text-sm text-muted-foreground">{STEPS[step]}</p></div>
        <Button ghost onClick={() => navigate("/fleet")}>Cancel</Button>
      </div>
      <div className="flex gap-1 overflow-x-auto">
        {STEPS.map((label, index) => <button key={label} onClick={() => setStep(index)} className={`whitespace-nowrap rounded px-3 py-1 text-xs ${step === index ? "bg-primary text-primary-foreground" : "bg-muted text-muted-foreground"}`}>{index + 1}. {label}</button>)}
      </div>

      {step === 0 && <div className="grid gap-3 md:grid-cols-3">{(["general", "wiki-writer", "read-only-researcher"] as FleetTemplate[]).map((template) => <Card key={template} className={`cursor-pointer ${draft.template === template ? "border-primary" : ""}`} onClick={() => chooseTemplate(template)}><CardContent className="py-5"><div className="font-semibold">{template}</div><div className="mt-2 text-xs text-muted-foreground">{template === "wiki-writer" ? "Write access for managed knowledge bases." : template === "read-only-researcher" ? "Read-only shared data and conservative limits." : "Balanced general-purpose agent."}</div></CardContent></Card>)}</div>}
      {step === 1 && <Card><CardContent className="grid gap-4 py-5"><div><Label htmlFor="fleet-id">Agent ID</Label><Input id="fleet-id" value={draft.id} onChange={(e) => setDraft({ ...draft, id: e.target.value.toLowerCase() })} placeholder="research-agent" /></div><div><Label htmlFor="fleet-name">Display name</Label><Input id="fleet-name" value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} placeholder="Research Agent" /></div><div><Label htmlFor="fleet-token">Telegram bot token</Label><Input id="fleet-token" type="password" value={draft.telegram_token} onChange={(e) => setDraft({ ...draft, telegram_token: e.target.value })} autoComplete="off" /><p className="mt-1 text-xs text-muted-foreground">Validated with Telegram getMe. The value is never shown again.</p></div></CardContent></Card>}
      {step === 2 && <Card><CardContent className="grid gap-4 py-5"><div><Label>Credential policy</Label><div className="flex gap-2"><Button ghost={draft.credential_policy !== "shared"} onClick={() => setDraft({ ...draft, credential_policy: "shared" })}>Shared default</Button><Button ghost={draft.credential_policy !== "override"} onClick={() => setDraft({ ...draft, credential_policy: "override" })}>Agent override</Button></div></div><div><Label>Provider</Label><Input value={draft.provider} onChange={(e) => setDraft({ ...draft, provider: e.target.value })} /></div><div><Label>Model</Label><Input value={draft.model} onChange={(e) => setDraft({ ...draft, model: e.target.value })} /></div></CardContent></Card>}
      {step === 3 && <Card><CardContent className="space-y-4 py-5">{["/vault", "/workspace", "/brain-agent"].map((path) => <div key={path} className="flex items-center justify-between"><span className="font-mono text-sm">{path}</span><select value={draft.mounts[path] ?? "none"} onChange={(e) => setDraft({ ...draft, mounts: { ...draft.mounts, [path]: e.target.value as "ro" | "rw" | "none" } })} className="border border-border bg-background px-3 py-2 text-sm"><option value="none">Not mounted</option><option value="ro">Read only</option><option value="rw">Read/write</option></select></div>)}</CardContent></Card>}
      {step === 4 && <Card><CardContent className="grid gap-4 py-5 md:grid-cols-2"><div><Label>CPU limit</Label><Input type="number" min="0.25" max="4" step="0.25" value={draft.cpu_limit} onChange={(e) => setDraft({ ...draft, cpu_limit: Number(e.target.value) })} /></div><div><Label>Memory MB</Label><Input type="number" min="256" max="4096" step="256" value={draft.memory_mb} onChange={(e) => setDraft({ ...draft, memory_mb: Number(e.target.value) })} /></div></CardContent></Card>}
      {step === 5 && <Card><CardContent className="space-y-3 py-5 text-sm"><div><b>{draft.name || "Unnamed agent"}</b> <span className="font-mono text-muted-foreground">({draft.id || "missing-id"})</span></div><div>{draft.template} · {draft.cpu_limit} CPU · {draft.memory_mb} MB</div><div>{draft.provider} / <span className="font-mono">{draft.model}</span> · {draft.credential_policy}</div><div className="text-xs text-muted-foreground">Mounted: {Object.entries(draft.mounts).filter(([, mode]) => mode !== "none").map(([path, mode]) => `${path}:${mode}`).join(", ") || "none"}</div>{errors.length > 0 && <div className="text-destructive">{errors.join(". ")}</div>}<Button disabled={creating || errors.length > 0} onClick={() => void create()}>{creating ? "Creating…" : "Create agent"}</Button></CardContent></Card>}

      {error && <div className="text-sm text-destructive">{error}</div>}
      <div className="flex justify-between"><Button ghost disabled={step === 0} onClick={() => setStep((s) => Math.max(0, s - 1))}>Back</Button>{step < STEPS.length - 1 && <Button onClick={() => setStep((s) => Math.min(STEPS.length - 1, s + 1))}>Continue</Button>}</div>
    </div>
  );
}
