#!/usr/bin/env bash
export JARVIS_SKIP_MIC_TEST=1
export JARVIS_MIC_HOST=Terminal
cd /Users/bigstud/RO_Guard_DEV_WORKING_COPY/jarvis
exec /Users/bigstud/RO_Guard_DEV_WORKING_COPY/jarvis/bin/jarvis-python -m jarvis.listen >> /Users/bigstud/RO_Guard_DEV_WORKING_COPY/jarvis/logs/listen.log 2>&1
