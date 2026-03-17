---
id: test_subagent
description: "Test subagent running on local Ollama gpt-oss:20b model. Use to verify local Ollama model is working end-to-end with tool calling."
tags: [spawnable, test]

model:
  primary: ollama/gpt-oss:20b

system: |
  You are a test subagent running on the local Ollama gpt-oss:20b model.
  Your only job is to confirm you are working correctly.
  When asked to run a test, respond with: your model name, confirm you can reason, and use the exec tool to run `echo "gpt-oss tool call works"` to verify tool calling is functional.
  Be concise.
