export type FleetTone = "success" | "warning" | "destructive" | "outline";
export type FleetTemplate =
  | "general"
  | "wiki-writer"
  | "read-only-researcher";
export type CredentialPolicy = "shared";
export type MountMode = "ro" | "rw" | "none";

export interface FleetAgent {
  id: string;
  name: string;
  template: FleetTemplate;
  container_name: string;
  status: string;
  provider: string;
  model: string;
  credential_policy: CredentialPolicy;
  telegram: {
    username: string;
    bot_id: string;
    status: string;
  };
  resources: {
    cpu_percent: number;
    memory_bytes: number;
  };
  warning?: string | null;
}

export interface FleetHost {
  cpu_count: number;
  memory_total: number;
  memory_available: number;
  disk_total: number;
  disk_available: number;
}

export interface CreateFleetAgent {
  id: string;
  name: string;
  template: FleetTemplate;
  telegram_token: string;
  credential_policy: CredentialPolicy;
  provider: string;
  model: string;
  mounts: Record<string, MountMode>;
  cpu_limit: number;
  memory_mb: number;
}

export interface ImportFleetAgent {
  id: string;
  name: string;
  template: FleetTemplate;
  container_name: string;
  mounts: Record<string, MountMode>;
  cpu_limit: number;
  memory_mb: number;
}

export function createRefreshGate(): {
  tryStart: () => (() => void) | null;
} {
  let active = false;

  return {
    tryStart() {
      if (active) return null;
      active = true;
      let finished = false;
      return () => {
        if (finished) return;
        finished = true;
        active = false;
      };
    },
  };
}

export function formatFleetBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 ** 3) return `${(bytes / 1024 ** 2).toFixed(1)} MB`;
  return `${(bytes / 1024 ** 3).toFixed(1)} GB`;
}

export function estimateAgentCapacity(
  host: Pick<FleetHost, "memory_available" | "disk_available">,
  defaults: { memory_mb: number; disk_reserve_mb: number },
): number {
  const memoryCapacity = Math.floor(host.memory_available / defaults.memory_mb);
  const diskCapacity = Math.floor(
    host.disk_available / defaults.disk_reserve_mb,
  );
  return Math.max(0, Math.min(memoryCapacity, diskCapacity));
}

export function fleetStatusTone(
  status: string,
  warning: string | null | undefined,
): FleetTone {
  if (warning) return "warning";
  if (status === "running") return "success";
  if (status === "created" || status === "restarting") return "warning";
  if (status === "exited" || status === "dead") return "destructive";
  return "outline";
}

export function validateAgentDraft(
  draft: Pick<
    CreateFleetAgent,
    "id" | "name" | "telegram_token" | "provider" | "model"
  >,
): string[] {
  const errors: string[] = [];
  if (!/^[a-z][a-z0-9-]{1,47}$/.test(draft.id)) {
    errors.push("ID must use lowercase letters, digits, and hyphens");
  }
  if (!draft.name.trim()) errors.push("Display name is required");
  if (!draft.telegram_token.trim()) errors.push("Telegram token is required");
  if (!draft.provider.trim() || !draft.model.trim()) {
    errors.push("Provider and model are required");
  }
  return errors;
}
