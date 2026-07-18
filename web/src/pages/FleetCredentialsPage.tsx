import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, KeyRound, RefreshCw } from "lucide-react";
import { Badge } from "@nous-research/ui/ui/components/badge";
import { Button } from "@nous-research/ui/ui/components/button";
import { Card, CardContent } from "@nous-research/ui/ui/components/card";
import { Input } from "@nous-research/ui/ui/components/input";
import { Label } from "@nous-research/ui/ui/components/label";
import { H2 } from "@nous-research/ui/ui/components/typography/h2";
import { api } from "@/lib/api";

const API_PROVIDERS = ["openrouter", "openai", "anthropic", "exa"] as const;

export default function FleetCredentialsPage() {
  const [configured, setConfigured] = useState<Set<string>>(new Set());
  const [provider, setProvider] = useState<(typeof API_PROVIDERS)[number]>("openrouter");
  const [secret, setSecret] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const response = await api.getFleetCredentials();
      setConfigured(new Set(response.providers.filter((p) => p.configured).map((p) => p.provider)));
    } catch (e) {
      setMessage(String(e));
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const save = async () => {
    if (!secret.trim()) return;
    setBusy(true);
    try {
      await api.setFleetCredential(provider, secret);
      setSecret("");
      setMessage(`${provider} credential updated and distributed.`);
      await load();
    } catch (e) {
      setMessage(String(e));
    } finally {
      setBusy(false);
    }
  };
  const importCodex = async () => {
    setBusy(true);
    try {
      await api.importFleetCodexAuth();
      setMessage("Current Codex authentication imported and distributed.");
      await load();
    } catch (e) {
      setMessage(String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto w-full max-w-4xl space-y-6 p-4">
      <div><H2>Fleet Credentials</H2><p className="text-sm text-muted-foreground">Shared defaults are copied into agents that inherit Fleet credentials. Secret values are never returned.</p></div>
      <Card><CardContent className="space-y-4 py-5"><div className="flex items-center justify-between"><div><div className="flex items-center gap-2 font-semibold"><KeyRound className="h-4 w-4" /> OpenAI Codex</div><p className="text-xs text-muted-foreground">Import the current host Codex OAuth session.</p></div>{configured.has("openai-codex") ? <Badge tone="success"><CheckCircle2 className="mr-1 h-3 w-3" /> configured</Badge> : <Badge tone="warning">missing</Badge>}</div><Button onClick={() => void importCodex()} disabled={busy}><RefreshCw className="mr-2 h-4 w-4" /> Import current Codex auth</Button></CardContent></Card>
      <Card><CardContent className="space-y-4 py-5"><div><Label htmlFor="fleet-provider">API provider</Label><select id="fleet-provider" value={provider} onChange={(e) => setProvider(e.target.value as typeof provider)} className="mt-1 w-full border border-border bg-background px-3 py-2">{API_PROVIDERS.map((item) => <option key={item} value={item}>{item}{configured.has(item) ? " · configured" : ""}</option>)}</select></div><div><Label htmlFor="fleet-secret">New API key</Label><Input id="fleet-secret" type="password" autoComplete="off" value={secret} onChange={(e) => setSecret(e.target.value)} placeholder="Stored once; never displayed again" /></div><Button disabled={busy || !secret.trim()} onClick={() => void save()}>Save and distribute</Button></CardContent></Card>
      {message && <div className="text-sm text-muted-foreground">{message}</div>}
    </div>
  );
}
