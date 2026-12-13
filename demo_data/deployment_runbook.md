# Deployment 503 response

## First checks

For an HTTP 503 after a deployment, inspect the reverse proxy upstream health check and confirm the application process is listening on its configured port. Compare the load balancer target status with the service readiness endpoint. Check that the application startup grace period has not expired before the process reports ready.

## Database and dependencies

Review the application log for database connection pool exhaustion, failed migrations, or an unavailable dependency. Confirm the configured database host and port from the approved deployment settings. Do not paste credentials into incident notes. Capture the request ID, deployment revision, and timestamp before changing a service.

## Safe response

Use the documented change process and ask the service owner before a production restart or rollback. NexusRAG suggestions are diagnostic checks only; it does not run commands, restart services, or alter production configuration.

## Readiness probe

The readiness endpoint checks database reachability separately from model readiness. A failed database check makes the API degraded. A local Ollama outage should not prevent document search; it does prevent answer generation.
