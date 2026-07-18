# Hermes Fleet deployment

Build the Fleet-enabled Hermes image, then merge this override with the host's
existing `ai-agents` Compose file:

```bash
docker build -t ai-agents/hermes:fleet-console-v1 .
docker compose \
  -f /home/hermes/ai-agents/docker-compose.yml \
  -f deploy/fleet/docker-compose.fleet.yml \
  config
docker compose \
  -f /home/hermes/ai-agents/docker-compose.yml \
  -f deploy/fleet/docker-compose.fleet.yml \
  up -d fleet-supervisor hermes
```

The dashboard remains bound to host localhost. The Supervisor publishes no TCP
port. Only the Supervisor receives the Docker socket; the dashboard communicates
through `fleet-runtime/supervisor.sock`.

Do not recreate both existing agents together. Import and recreate one idle
agent at a time after the console health check succeeds.
