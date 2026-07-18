import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Button } from "@nous-research/ui/ui/components/button";
import { Card, CardContent } from "@nous-research/ui/ui/components/card";
import { Input } from "@nous-research/ui/ui/components/input";
import { Label } from "@nous-research/ui/ui/components/label";
import { H2 } from "@nous-research/ui/ui/components/typography/h2";
import { api } from "@/lib/api";
import type { ImportFleetAgent } from "@/lib/fleet";

const PRESETS: Record<"hermes" | "hermes-localbot", ImportFleetAgent> = {
  hermes: {
    id: "wiki",
    name: "Wiki Writer",
    template: "wiki-writer",
    container_name: "hermes",
    data_host_path: "/home/hermes/.hermes",
    credential_policy: "shared",
    provider: "openai-codex",
    model: "gpt-5.4",
    mounts: { "/vault": "rw", "/workspace": "ro", "/brain-agent": "rw" },
    cpu_limit: 1,
    memory_mb: 1536,
  },
  "hermes-localbot": {
    id: "local-reader",
    name: "Local Reader",
    template: "read-only-researcher",
    container_name: "hermes-localbot",
    data_host_path: "/home/hermes/.hermes-localbot",
    credential_policy: "shared",
    provider: "openai-codex",
    model: "gpt-5.4",
    mounts: { "/vault": "ro", "/workspace": "ro", "/brain-agent": "ro" },
    cpu_limit: 1,
    memory_mb: 1024,
  },
};

export default function FleetImportPage() {
  const navigate = useNavigate();
  const [draft, setDraft] = useState<ImportFleetAgent>(PRESETS.hermes);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    setBusy(true);
    try {
      const agent = await api.importFleetAgent(draft);
      navigate(`/fleet/${agent.id}`);
    } catch (e) {
      setError(String(e));
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto w-full max-w-3xl space-y-6 p-4">
      <div className="flex items-center justify-between"><div><H2>Import existing agent</H2><p className="text-sm text-muted-foreground">Discovery does not stop or recreate the running container.</p></div><Button ghost onClick={() => navigate("/fleet")}>Cancel</Button></div>
      <div className="flex gap-2"><Button ghost onClick={() => setDraft(PRESETS.hermes)}>Wiki Writer preset</Button><Button ghost onClick={() => setDraft(PRESETS["hermes-localbot"])}>Local Reader preset</Button></div>
      <Card><CardContent className="grid gap-4 py-5 md:grid-cols-2"><div><Label>Agent ID</Label><Input value={draft.id} onChange={(e) => setDraft({ ...draft, id: e.target.value })} /></div><div><Label>Display name</Label><Input value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} /></div><div><Label>Container name</Label><Input value={draft.container_name} onChange={(e) => setDraft({ ...draft, container_name: e.target.value })} /></div><div><Label>Existing data path</Label><Input value={draft.data_host_path} onChange={(e) => setDraft({ ...draft, data_host_path: e.target.value })} /></div><div><Label>Provider</Label><Input value={draft.provider} onChange={(e) => setDraft({ ...draft, provider: e.target.value })} /></div><div><Label>Model</Label><Input value={draft.model} onChange={(e) => setDraft({ ...draft, model: e.target.value })} /></div></CardContent></Card>
      <Card><CardContent className="space-y-3 py-5"><p className="text-sm">The Supervisor reads the existing container's Telegram credential internally, validates it, and stores a private Fleet copy. No token is returned to the browser.</p><p className="text-xs text-muted-foreground">After discovery, stop the agent during an idle window and use Adopt from its detail page to recreate it with Fleet labels while keeping the same data path.</p><Button disabled={busy} onClick={() => void submit()}>{busy ? "Discovering…" : "Discover agent"}</Button></CardContent></Card>
      {error && <div className="text-sm text-destructive">{error}</div>}
    </div>
  );
}
