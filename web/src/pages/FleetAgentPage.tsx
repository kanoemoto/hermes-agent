import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Play, RotateCw, Square, Trash2 } from "lucide-react";
import { Badge } from "@nous-research/ui/ui/components/badge";
import { Button } from "@nous-research/ui/ui/components/button";
import { Card, CardContent } from "@nous-research/ui/ui/components/card";
import { H2 } from "@nous-research/ui/ui/components/typography/h2";
import { api } from "@/lib/api";
import {
  fleetStatusTone,
  formatFleetBytes,
  type FleetAgent,
} from "@/lib/fleet";

const TABS = [
  "Overview",
  "Model & Auth",
  "Telegram",
  "Permissions",
  "Logs",
  "Advanced",
] as const;

export default function FleetAgentPage() {
  const { agentId = "" } = useParams();
  const navigate = useNavigate();
  const [agent, setAgent] = useState<FleetAgent | null>(null);
  const [tab, setTab] = useState<(typeof TABS)[number]>("Overview");
  const [logs, setLogs] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setAgent(await api.getFleetAgent(agentId));
      setError(null);
    } catch (e) {
      setError(String(e));
    }
  }, [agentId]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (tab !== "Logs") return;
    const poll = async () => {
      try {
        setLogs((await api.getFleetLogs(agentId, 300)).lines);
      } catch (e) {
        setError(String(e));
      }
    };
    void poll();
    const timer = window.setInterval(poll, 3000);
    return () => window.clearInterval(timer);
  }, [agentId, tab]);

  const lifecycle = async (action: "start" | "stop" | "restart") => {
    setBusy(true);
    try {
      setAgent(await api.fleetLifecycle(agentId, action));
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    if (!window.confirm(`Delete ${agent?.name}? Data will be recoverable for 30 days.`)) return;
    setBusy(true);
    try {
      await api.deleteFleetAgent(agentId);
      navigate("/fleet");
    } catch (e) {
      setError(String(e));
      setBusy(false);
    }
  };

  if (!agent) {
    return <div className="p-6 text-muted-foreground">{error ?? "Loading agent…"}</div>;
  }

  return (
    <div className="mx-auto w-full max-w-6xl space-y-5 p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <button className="text-xs text-muted-foreground" onClick={() => navigate("/fleet")}>
            ← Agent Fleet
          </button>
          <div className="mt-1 flex items-center gap-3">
            <H2>{agent.name}</H2>
            <Badge tone={fleetStatusTone(agent.status, agent.warning)}>
              {agent.status}
            </Badge>
          </div>
          <div className="text-sm text-muted-foreground">
            @{agent.telegram.username} · {agent.container_name}
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          {agent.status === "discovered" && (
            <Button
              disabled={busy}
              onClick={async () => {
                if (!window.confirm("Adopt this stopped container into Fleet management?")) return;
                setBusy(true);
                try {
                  setAgent(await api.adoptFleetAgent(agentId));
                } catch (e) {
                  setError(String(e));
                } finally {
                  setBusy(false);
                }
              }}
            >
              Adopt
            </Button>
          )}
          <Button ghost disabled={busy} onClick={() => void lifecycle("start")}>
            <Play className="mr-2 h-4 w-4" /> Start
          </Button>
          <Button ghost disabled={busy} onClick={() => void lifecycle("stop")}>
            <Square className="mr-2 h-4 w-4" /> Stop
          </Button>
          <Button ghost disabled={busy} onClick={() => void lifecycle("restart")}>
            <RotateCw className="mr-2 h-4 w-4" /> Restart
          </Button>
        </div>
      </div>

      <div className="flex gap-1 overflow-x-auto border-b border-border">
        {TABS.map((item) => (
          <button
            key={item}
            onClick={() => setTab(item)}
            className={`whitespace-nowrap px-3 py-2 text-sm ${
              tab === item ? "border-b-2 border-primary text-primary" : "text-muted-foreground"
            }`}
          >
            {item}
          </button>
        ))}
      </div>

      {error && <div className="text-sm text-destructive">{error}</div>}

      {tab === "Overview" && (
        <div className="grid gap-4 md:grid-cols-2">
          <Card><CardContent className="py-5"><div className="text-xs text-muted-foreground">MODEL</div><div className="mt-2 font-mono">{agent.provider} / {agent.model}</div><Badge tone="outline">{agent.credential_policy}</Badge></CardContent></Card>
          <Card><CardContent className="py-5"><div className="text-xs text-muted-foreground">TELEGRAM</div><div className="mt-2">@{agent.telegram.username}</div><Badge tone={agent.telegram.status === "healthy" ? "success" : "outline"}>{agent.telegram.status}</Badge></CardContent></Card>
          <Card><CardContent className="py-5"><div className="text-xs text-muted-foreground">CPU</div><div className="mt-2 text-2xl">{agent.resources.cpu_percent.toFixed(1)}%</div></CardContent></Card>
          <Card><CardContent className="py-5"><div className="text-xs text-muted-foreground">MEMORY</div><div className="mt-2 text-2xl">{formatFleetBytes(agent.resources.memory_bytes)}</div></CardContent></Card>
        </div>
      )}
      {tab === "Model & Auth" && <Card><CardContent className="space-y-3 py-5"><div><div className="text-xs text-muted-foreground">Provider</div><div>{agent.provider}</div></div><div><div className="text-xs text-muted-foreground">Model</div><div className="font-mono">{agent.model}</div></div><div><div className="text-xs text-muted-foreground">Credential policy</div><Badge tone="outline">{agent.credential_policy}</Badge></div><p className="text-xs text-muted-foreground">Credential values are never returned by the Fleet API. Use the existing Models and Keys flows to renew the selected agent.</p></CardContent></Card>}
      {tab === "Telegram" && <Card><CardContent className="space-y-2 py-5"><div>@{agent.telegram.username}</div><div className="font-mono text-xs">Bot ID {agent.telegram.bot_id}</div><Badge tone="success">{agent.telegram.status}</Badge></CardContent></Card>}
      {tab === "Permissions" && <Card><CardContent className="py-5 text-sm text-muted-foreground">Mount permissions are fixed by the Fleet manifest and can only be changed while the agent is stopped.</CardContent></Card>}
      {tab === "Logs" && <pre className="max-h-[60vh] overflow-auto whitespace-pre-wrap border border-border bg-background/50 p-4 font-mono text-xs">{logs.length ? logs.join("\n") : "No logs available."}</pre>}
      {tab === "Advanced" && <Card><CardContent className="space-y-4 py-5"><p className="text-sm text-muted-foreground">Deleting removes the container and quarantines its data for 30 days.</p><Button onClick={() => void remove()} disabled={busy}><Trash2 className="mr-2 h-4 w-4" /> Delete agent</Button></CardContent></Card>}
    </div>
  );
}
