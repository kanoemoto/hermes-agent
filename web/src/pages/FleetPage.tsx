import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Bot,
  Cpu,
  HardDrive,
  MemoryStick,
  Plus,
  RefreshCw,
  ShieldAlert,
} from "lucide-react";
import { Badge } from "@nous-research/ui/ui/components/badge";
import { Button } from "@nous-research/ui/ui/components/button";
import { Card, CardContent } from "@nous-research/ui/ui/components/card";
import { H2 } from "@nous-research/ui/ui/components/typography/h2";
import { api } from "@/lib/api";
import {
  createRefreshGate,
  estimateAgentCapacity,
  fleetStatusTone,
  formatFleetBytes,
  type FleetAgent,
  type FleetHost,
} from "@/lib/fleet";

function HostCard({
  icon: Icon,
  label,
  value,
}: {
  icon: typeof Cpu;
  label: string;
  value: string;
}) {
  return (
    <Card>
      <CardContent className="flex items-center gap-3 py-4">
        <Icon className="h-5 w-5 text-primary" />
        <div>
          <div className="text-xs uppercase tracking-wider text-muted-foreground">
            {label}
          </div>
          <div className="font-mono text-lg">{value}</div>
        </div>
      </CardContent>
    </Card>
  );
}

export default function FleetPage() {
  const navigate = useNavigate();
  const [agents, setAgents] = useState<FleetAgent[]>([]);
  const [host, setHost] = useState<FleetHost | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const refreshGate = useMemo(createRefreshGate, []);

  const load = useCallback(async () => {
    const finish = refreshGate.tryStart();
    if (!finish) return;
    setLoading(true);
    try {
      const [fleet, capacity] = await Promise.all([
        api.getFleetAgents(),
        api.getFleetHost(),
      ]);
      setAgents(fleet.agents);
      setHost(capacity);
      setError(null);
    } catch (e) {
      setError(String(e));
    } finally {
      finish();
      setLoading(false);
    }
  }, [refreshGate]);

  useEffect(() => {
    void load();
    const timer = window.setInterval(load, 5000);
    return () => window.clearInterval(timer);
  }, [load]);

  const counts = useMemo(
    () => ({
      healthy: agents.filter((a) => a.status === "running" && !a.warning).length,
      warning: agents.filter((a) => Boolean(a.warning)).length,
      stopped: agents.filter((a) => a.status !== "running").length,
    }),
    [agents],
  );
  const capacity = host
    ? estimateAgentCapacity(
        {
          memory_available: host.memory_available / (1024 * 1024),
          disk_available: host.disk_available / (1024 * 1024),
        },
        { memory_mb: 1024, disk_reserve_mb: 2048 },
      )
    : 0;

  return (
    <div className="mx-auto w-full max-w-7xl space-y-6 p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <H2>Agent Fleet</H2>
          <p className="text-sm text-muted-foreground">
            {counts.healthy} healthy · {counts.warning} warning · {counts.stopped} stopped
          </p>
        </div>
        <div className="flex gap-2">
          <Button ghost onClick={() => void load()} disabled={loading}>
            <RefreshCw className="mr-2 h-4 w-4" />
            Refresh
          </Button>
          <Button ghost onClick={() => navigate("/fleet/credentials")}>
            Credentials
          </Button>
          <Button ghost onClick={() => navigate("/fleet/import")}>
            Import
          </Button>
          <Button onClick={() => navigate("/fleet/new")}>
            <Plus className="mr-2 h-4 w-4" />
            New agent
          </Button>
        </div>
      </div>

      {error && (
        <Card>
          <CardContent className="flex items-center gap-3 py-4 text-destructive">
            <ShieldAlert className="h-5 w-5" />
            Fleet Supervisor unavailable: {error}
          </CardContent>
        </Card>
      )}

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <HostCard icon={Cpu} label="CPU" value={`${host?.cpu_count ?? "—"} cores`} />
        <HostCard
          icon={MemoryStick}
          label="Available RAM"
          value={host ? formatFleetBytes(host.memory_available) : "—"}
        />
        <HostCard
          icon={HardDrive}
          label="Available disk"
          value={host ? formatFleetBytes(host.disk_available) : "—"}
        />
        <HostCard icon={Bot} label="Estimated capacity" value={`+${capacity} agents`} />
      </div>

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {agents.map((agent) => (
          <Link
            to={`/fleet/${agent.id}`}
            key={agent.id}
            className="block rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <Card className="h-full cursor-pointer transition-colors hover:border-primary">
              <CardContent className="space-y-4 py-5">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="font-semibold">{agent.name}</div>
                    <div className="text-xs text-muted-foreground">
                      @{agent.telegram.username} · {agent.template}
                    </div>
                  </div>
                  <Badge tone={fleetStatusTone(agent.status, agent.warning)}>
                    {agent.warning ? "warning" : agent.status}
                  </Badge>
                </div>
                <div className="grid grid-cols-2 gap-3 text-sm">
                  <div>
                    <div className="text-xs text-muted-foreground">Model</div>
                    <div className="truncate font-mono">{agent.model}</div>
                  </div>
                  <div>
                    <div className="text-xs text-muted-foreground">Auth</div>
                    <div>{agent.credential_policy}</div>
                  </div>
                  <div>
                    <div className="text-xs text-muted-foreground">CPU</div>
                    <div>{agent.resources.cpu_percent.toFixed(1)}%</div>
                  </div>
                  <div>
                    <div className="text-xs text-muted-foreground">RAM</div>
                    <div>{formatFleetBytes(agent.resources.memory_bytes)}</div>
                  </div>
                </div>
                {agent.warning && (
                  <div className="border-l-2 border-warning pl-3 text-xs text-warning">
                    {agent.warning}
                  </div>
                )}
              </CardContent>
            </Card>
          </Link>
        ))}
        {!loading && agents.length === 0 && !error && (
          <Card className="border-dashed">
            <CardContent className="py-10 text-center text-muted-foreground">
              No managed agents yet. Import an existing agent or create one.
            </CardContent>
          </Card>
        )}
      </div>
    </div>
  );
}
