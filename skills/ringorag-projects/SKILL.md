---
name: ringorag-projects
description: "List all RingoRag projects with descriptions. Usage: /ringorag-projects"
user-invocable: true
command-dispatch: tool
command-tool: exec
---

# /ringorag-projects — List RingoRag Projects

When invoked as a slash command, this skill dispatches directly to the exec tool with:

```
python3 /home/andrei/.openclaw/workspace/ringorag/list_projects.py
```

No model token usage. Output is returned verbatim.
