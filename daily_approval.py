import os, hmac, hashlib, json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
import requests

def qatar_day():
    return datetime.now(ZoneInfo('Asia/Qatar')).date().isoformat()

def token(run_id, topic_id, day):
    key = os.environ['APPROVAL_SIGNING_KEY']
    if len(key) < 32:
        raise ValueError('Signing key must have at least 32 characters')
    return hmac.new(key.encode(), f'{run_id}:{topic_id}:{day}'.encode(), hashlib.sha256).hexdigest()

def validate_expiry(record, day, now=None):
    now = now or datetime.now(timezone.utc)
    try:
        generated = datetime.fromisoformat(record['generated_at'])
        if generated.tzinfo is None or generated.astimezone(ZoneInfo('Asia/Qatar')).date().isoformat() != day:
            raise ValueError('Invalid generation date')
        if generated > now or now.astimezone(ZoneInfo('Asia/Qatar')).date().isoformat() != day:
            raise ValueError('Expired or future approval')
    except (KeyError, TypeError, ValueError) as exc:
        raise SystemExit('Invalid or expired approval (same-day Qatar time; legacy drafts require regeneration)') from exc

def main():
    run, topic, day, signature = (os.environ[k] for k in ('DRAFT_RUN_ID','TOPIC_ID','BRIEF_DAY','APPROVAL_TOKEN'))
    if not run.isdecimal() or topic not in ('1','2','3') or not hmac.compare_digest(token(run,topic,day),signature):
        raise SystemExit('Invalid or expired approval')
    records = json.loads(Path('approved/drafts.json').read_text())
    filename = f'strategy_weekly_option_{topic}.html'
    if not 1 <= len(records) <= 3 or not any(str(r['topic_id'])==topic and r['html_file']==filename for r in records):
        raise SystemExit('Invalid draft manifest')
    record = next(r for r in records if str(r['topic_id']) == topic and r['html_file'] == filename)
    validate_expiry(record, day)
    article = Path('approved',filename)
    if not article.is_file() or not article.stat().st_size:
        raise SystemExit('Missing article')
    if not os.environ.get('DB_STRATEGY_WEEKLY_FINAL_EMAIL_TO','').strip():
        raise SystemExit('Missing final recipients')
    import send_email
    import sys
    url = os.environ['SUPABASE_URL'].rstrip('/')+'/rest/v1/daily_strategy_approval'
    key = os.environ['SUPABASE_SERVICE_ROLE_KEY']
    headers={'apikey':key,'Authorization':'Bearer '+key,'Prefer':'return=minimal'}
    response=requests.post(url,headers=headers,json={'brief_day':day,'run_id':run,'topic_id':int(topic)},timeout=30)
    if response.status_code==409:
        print('Daily selection already locked; no email sent'); return
    response.raise_for_status()
    sys.argv=['send_email.py',str(article)]
    send_email.main()
    response=requests.patch(url,params={'brief_day':'eq.'+day},headers=headers,json={'status':'sent'},timeout=30)
    response.raise_for_status()

if __name__=='__main__': main()

    

    
