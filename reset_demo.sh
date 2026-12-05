#!/bin/bash
# Reset the demo to pre-sync state. Streamlit can keep running.
cd "$(dirname "$0")"
pkill -f "chase.worker" 2>/dev/null
rm -f chase.db chase.db-wal chase.db-shm chase.db-journal intake/*.txt intake/*.csv intake/*.opus intake/*.eml
person1_rules/.venv/bin/python -m chase.worker \
  --pack keane-keith-pack-full --db chase.db --intake intake --once
nohup person1_rules/.venv/bin/python -m chase.worker \
  --pack keane-keith-pack-full --db chase.db --intake intake \
  > /tmp/worker.log 2>&1 &
echo "Reset: fresh db, files pending sync. Reload localhost:8501"
