#!/bin/bash
# Make a colour-code-free copy of every raw session log, once.
# Skip the copies themselves: "*.log" also matches "x.clean.log", and before
# this guard every launch produced x.clean.clean.log, x.clean.clean.clean.log ...
for f in /opt/mora02/claude/sessions/raw/*.log; do
    case "$f" in *.clean.log) continue ;; esac
    clean="${f%.log}.clean.log"
    if [ ! -f "$clean" ]; then
        ansi2txt < "$f" > "$clean"
        echo "Bereinigt: $clean"
    fi
done
