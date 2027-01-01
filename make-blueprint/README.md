# Make.com scenario design

This is an implementation-ready scenario specification for recreating the demo flow in Make.com. The app's API is the system of record; this document maps the scenario modules to Make modules.

1. **Webhooks → Custom webhook**: receive lead payload `{name,email,company,phone,source,notes}`.
2. **Tools → Set variables**: normalize email, phone, source; reject missing required values.
3. **HTTP → Make a request**: `POST http://YOUR_HOST/api/leads` with JSON body. The app validates, classifies and queues a voice task.
4. **Router**: route `automation.category` into enterprise / high-intent / sales-qualified / needs-review paths.
5. **CRM module (HubSpot)**: create or update contact and company; store `flowops_lead_id` and classification.
6. **FreJun Teler / voice provider HTTP module**: in a real deployment, call the approved outbound-call endpoint; for this portfolio demo, call simulation is performed in the FlowOps UI.
7. **Webhooks → Custom webhook**: receive call status events; map event ID and call metadata.
8. **HTTP → Make a request**: POST event to `/api/webhooks/voice`, signing the raw body with HMAC-SHA256 using `FLOWOPS_WEBHOOK_SECRET` and header `X-Flowops-Signature: sha256=<hex>`; set `X-Event-Id` to provider event ID.
9. **AI / LLM module**: summarize transcript, extract intent, sentiment, next action. Require JSON output and validate before writing CRM fields.
10. **HubSpot / email module**: update call properties and send approved follow-up for no-answer / voicemail / requested demo.
11. **Error handler**: use Make incomplete executions; retry transient 429/5xx with backoff, alert Slack after repeated failures, and route permanent 4xx to a review queue.

## Production safeguards
- Use a unique provider event ID for idempotency.
- Never log API keys, full transcripts, payment data or unnecessary personal data.
- Use a dedicated secret in Make and the API environment; rotate it.
- Add a consent / calling-hours check before any real outbound call.
- Replace localhost with an HTTPS deployed API URL before connecting Make.com.
