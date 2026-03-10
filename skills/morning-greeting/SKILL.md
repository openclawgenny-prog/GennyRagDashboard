---
name: morning-greeting
description: "Deliver a rich morning briefing to the user on their first message of the day (after 05:30 local time). Spawn a subagent using this skill when the user sends their first message in the morning after a night gap, and no morning greeting has been delivered today yet. The briefing includes date greeting, planned tasks, Den Haag weather, freezing pipe warning, world news headlines, AI news headlines, OpenClaw tips, and a Dutch Word of the Day. Track delivery in memory/heartbeat-state.json under key morning_greeting_date. Do NOT trigger if morning_greeting_date equals today's date."
---

# Morning Greeting Skill

Deliver a complete morning briefing for Andrei (MrGreen), Den Haag, Netherlands. Timezone: Europe/Amsterdam.

## Trigger Conditions
- First message of the day after 05:30 local time
- `memory/heartbeat-state.json` → `morning_greeting_date` ≠ today's date (YYYY-MM-DD)
- If already delivered today, skip entirely

## Delivery Steps (run in parallel where possible)

### 1. Greeting Header
```
Hello Master Andrei. Today is {weekday}, {DD Month YYYY}.
```

### 2. Planned Tasks
- Read `memory/YYYY-MM-DD.md` (today) and `MEMORY.md` for any tasks or reminders noted
- List them as a short bullet list; if none, say "No tasks noted for today."

### 3. Weather — Den Haag
- Use the **weather** skill (Open-Meteo) or `web_fetch https://wttr.in/Den+Haag?format=3`
- Show: current conditions, high/low, precipitation chance

### 4. Disk Usage Check
- Run `df -h /` and parse the `Use%` column for the root filesystem
- If usage ≥ 85% → include a warning: **⚠️ Disk at {X}% — consider cleaning up.**
- If below 85%, skip this section entirely

### 5. Freezing Pipe Warning
- If any day in the next 3 days has min temp < 2°C → output bold warning:
  **⚠️ Freezing risk! Check sauna pipes — temps dropping below 2°C.**

### 6. Top 5 World News Headlines (yesterday)
- Use `agent-browser` skill or `web_search` to fetch yesterday's top world headlines
- Format: numbered list with source

### 7. Top 5 AI News Headlines (yesterday)
- Query: "AI artificial intelligence news {yesterday's date}"
- Use `web_search` or `agent-browser`
- Format: numbered list with source

### 8. Top 5 OpenClaw Tips
- Search Reddit (r/openclaw or r/AIAssistants) and/or YouTube for OpenClaw tips/tricks
- Use `web_search query="openclaw tips tricks site:reddit.com OR site:youtube.com"`
- List 5 practical tips; if insufficient results, use docs at https://docs.openclaw.ai

### 9. Word of the Day (Dutch)
- Pick an advanced, interesting Dutch word not commonly known to learners
- Format:
  ```
  📖 **Woord van de Dag:** {word}
  *{part of speech}* — {English definition}
  Example: "{Dutch sentence}" ({English translation})
  ```

## After Delivery
1. Update `memory/heartbeat-state.json`:
   ```json
   { "morning_greeting_date": "YYYY-MM-DD" }
   ```
   Merge with existing keys — do not overwrite the whole file.
2. Append a brief note to `memory/YYYY-MM-DD.md`: `Morning greeting delivered.`

## Format Notes
- Output is for **webchat** — markdown is supported
- Keep sections compact; use headers (`###`) to separate
- Total length: aim for ~60–80 lines, dense but scannable
