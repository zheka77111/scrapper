#!/bin/sh

mkdir -p /var/run /var/spool/cron/crontabs /var/log/cron
touch /var/log/cron.log && chmod 644 /var/log/cron.log

CRON_SCHEDULE="${CRON_SCHEDULE:-* * * * *}"
echo "$(date): Starting cron: $CRON_SCHEDULE" >> /var/log/cron.log

# ✅ ПРОСТАЯ строка БЕЗ $(env) — только расписание + команда
echo "$CRON_SCHEDULE cd /app && /app/.venv/bin/python /app/app.py >> /var/log/cron.log 2>&1" | crontab -

echo "$(date): Crontab OK" >> /var/log/cron.log
crontab -l >> /var/log/cron.log

exec cron -f >> /var/log/cron.log 2>&1
