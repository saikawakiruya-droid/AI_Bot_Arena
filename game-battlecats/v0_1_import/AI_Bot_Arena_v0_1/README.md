# AI Bot Arena v0.1

Python 3.10+ / standard library only. Minecraft is **not required**.

## Windows quick start

Open the folder in VS Code, then open PowerShell terminal:

```powershell
py -3 main.py
py -3 main.py --matches 10
py -3 -m unittest discover -s tests -v
```

If `py -3` is unavailable, try `python` instead.

The logs are written to `logs/match_<seed>.jsonl`, `logs/actions_<seed>.jsonl`, and `logs/summary.json`.

## Two bot styles

- **Script bot**: edit `bots/script_example.py`, function `decide(observation)`.
- **Japanese rule bot**: edit `bots/rules_ja.txt`. Supported conditions: `常に`, `資金がN以上`, `敵がN体以上`. Supported actions: `剣士を召喚`, `盾兵を召喚`, `弓兵を召喚`, `資金強化`, `待機`. Rules are evaluated top-to-bottom, first match wins. Rules do not automatically check affordability; invalid actions are logged.

## Live AI agent connection

Terminal 1:

```powershell
py -3 examples/live_agent_server.py
```

Terminal 2:

```powershell
py -3 main.py --agent-url http://127.0.0.1:8765/decide
```

The server is a **mock agent**: replace its `choose` logic with a call to your chosen AI model. The arena sends one JSON observation per decision; the endpoint must return an action JSON object. Timeouts or errors are logged and the bot waits. `--interval 5` means one decision every 5 simulation ticks. This is **in-match decision making**, but not real-time wall-clock rendering: the simulator runs as quickly as possible and waits for each HTTP decision synchronously.

### Request example

```json
{"tick":0,"player":0,"money":150,"income":10,"my_base_hp":1000,"enemy_base_hp":1000,"my_units":[],"enemies":[],"available_actions":["spawn","upgrade_income","wait"]}
```

### Response example

```json
{"action":"spawn","unit":"swordsman"}
```

## Limitations / security

- Prototype is a **headless** 1-lane simulator, not a Minecraft mod or graphical application.
- `ScriptBot` imports Python code **without sandboxing**. Only execute trusted scripts. Before running AI-generated scripts, implement process/container isolation with resource limits and no filesystem/network access.
- Live HTTP is restricted to localhost in this starter. The example server does not call an LLM or perform automatic post-match optimization.
- No matchmaking, replay GUI, stochastic combat, cooldowns for summoning, or fair benchmark suite yet.
- The current deterministic game rules are illustrative and need balance testing.
- For competitive evaluation, run both player positions, multiple seeds and multiple opponent strategies; save bot versions and never let agents read hidden opponent state.
