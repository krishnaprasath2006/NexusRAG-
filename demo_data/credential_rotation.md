# Staging credential rotation

## Approved sequence

Create a new staging database credential in the local secret manager. Update the staging environment reference, deploy the staging service, and run the connection health check. Verify the new credential works before revoking the previous staging credential. Record the change ticket and the rotation date.

## Production boundary

This runbook describes staging only. Production credentials require the production change approval process and a separate owner review. Never paste a credential value into chat, logs, or an incident report.

## Recovery

If staging cannot connect after the update, restore the previous secret reference while the new credential is checked. Do not revoke a credential until the replacement is confirmed.
