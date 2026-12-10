# DB Daily Opportunities & Risks

## Setup (existing GitHub repository)
1. Back up your current main branch. Replace the repository files with this ZIP's contents, including the hidden `.github` directory. Keep the two existing workflow filenames; do not create parallel weekly workflows. Disable any old Make scenario that schedules drafts or sends final emails directly. The `legacy/` folder is reference only.
2. In your existing Supabase project, run `daily_approval_schema.sql` in SQL Editor. This adds a separate table; existing bank metrics are unchanged.
3. GitHub > Settings > Secrets and variables > Actions: keep existing secrets `DB_STRATEGY_WEEKLY_SUPABASE_URL`, `DB_STRATEGY_WEEKLY_SUPABASE_KEY`, `ANTHROPIC_API_KEY`, `DB_LOGO_URL`, `DB_STRATEGY_WEEKLY_RESEND_API_KEY`, `DB_STRATEGY_WEEKLY_EMAIL_FROM`, `DB_STRATEGY_WEEKLY_FINAL_EMAIL_TO`. The Supabase key must be service role. Change `DB_STRATEGY_WEEKLY_APPROVER_EMAIL` to your manager's address; add `DB_STRATEGY_BACKUP_EMAIL` with your address. Add `APPROVAL_SIGNING_KEY` with a random secret of at least 32 characters (e.g. `openssl rand -hex 32`). Do not share it with Make. Update `APPROVAL_WEBHOOK_URL` as below.
4. Configure Make as described below before enabling the daily workflow. Keep your existing GitHub connection if it has Actions write access; otherwise use a fine-grained token scoped to this repository with Actions read/write. Never put the GitHub token in an email or browser form.

## Make approval scenario (manual configuration, not an import blueprint)
Create a Custom Webhook and enable HTTP method capture in its advanced settings. Use its URL (without query string) as `APPROVAL_WEBHOOK_URL`. Enable sequential processing if available. Use a router with mutually exclusive filters:

* GET: return HTTP 200 using Webhook Response, Content-Type `text/html`, Cache-Control `no-store`. Show a confirmation form only; do NOT dispatch GitHub on GET. This prevents ordinary Outlook link scanners from approving articles. Map the incoming run_id, topic_id, day, token into hidden fields. Before interpolating, filter run_id to digits, topic_id to 1/2/3, day to YYYY-MM-DD, token to 64 lowercase hex characters; reject malformed input. Example body (replace placeholders using Make mapping):

```html
<form method="post" action="YOUR_WEBHOOK_URL">
<input type="hidden" name="run_id" value="MAPPED_RUN_ID">
<input type="hidden" name="topic_id" value="MAPPED_TOPIC_ID">
<input type="hidden" name="day" value="MAPPED_DAY">
<input type="hidden" name="token" value="MAPPED_TOKEN">
<p>Confirm selection of this article for today's distribution.</p>
<button type="submit">Confirm approval</button>
</form>
```

* POST: validate the same four fields. HTTP > Make a request: POST `https://api.github.com/repos/OWNER/REPO/actions/workflows/final_send_manual.yml/dispatches`. Headers Authorization `Bearer YOUR_GITHUB_TOKEN`, Accept `application/vnd.github+json`, Content-Type `application/json`. JSON body (map all values as strings):

```json
{"ref":"main","inputs":{"run_id":"MAPPED_RUN_ID","topic_id":"MAPPED_TOPIC_ID","day":"MAPPED_DAY","token":"MAPPED_TOKEN"}}
```

On HTTP 204, return a Webhook Response saying `Approval submitted. Only the first valid selection for today will be distributed. Submission is not confirmation of delivery.` Other methods or invalid fields: return 400/405 without dispatch. Do not connect any direct Resend send module. GitHub validates the signed approval and atomically locks the day in Supabase. Treat webhook execution logs and GitHub dispatch inputs as sensitive. Links are bearer credentials, not authenticated identities: manager and backup share the same rights; forwarding a link transfers those rights. If bank policy requires named authenticated approvals, use an authenticated approval platform instead.

## Test before production
Temporarily change final recipients to your own test address and manager/backup to controlled test mailboxes. Run the draft workflow manually from Actions. Confirm three complete options, manager To and backup CC, and uploaded artifacts. Open an approval link without confirming: no final send. Confirm one option, then confirm another: only one email should arrive. Compare final HTML to the chosen artifact (logo CID transformation is expected). Check Supabase status `sent`. Test an invalid token and an expired date: neither should send. Use a separate test Supabase project or clear the test day's row ONLY after verifying it was a test send, before switching to production. Never clear a production row merely to retry. Use a new workflow dispatch rather than rerunning a draft job. Restore production recipients and enable schedule.

## Operation and limitations
Daily 04:00 UTC / 07:00 Qatar, seven days a week. GitHub scheduling is best effort and can be delayed. The first valid confirmed request to acquire the database lock wins, not necessarily the first click if GitHub queues requests differently. Approvals expire at Qatar midnight. No approval means no distribution. If fewer than three eligible stories are found, generation fails rather than fabricating news. Discovery uses a two-day Google News window and prompts preference for the last 24 hours; other existing feeds and ranking remain in place. Cross-day article deduplication is not implemented. Existing model configuration is retained and must be valid for your Anthropic account.

A `claimed` row means a send was attempted or reserved, not necessarily delivered. If the workflow fails after claiming, check Resend logs before any recovery. Do not blindly delete the row or resend: a provider may have accepted the message before the failure. The lock intentionally favors preventing duplicate sends over automatic retries. Existing final BCC distribution is retained, with the manager in To. Backup is CC'd on drafts only. No automatic backup delay or manager-only priority is imposed. No live external services were tested in preparing this ZIP.

    
