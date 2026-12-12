## New agent

- Agent file: `agents/your_file.py`
- What it does, in one sentence:

## Checklist

- [ ] One file in the `agents` folder with a `decide(obs, state, cfg)` function
- [ ] One entry in `agents.toml` with `kind = "file"` and `group = "community"`
- [ ] `python -m nobacktest check-agents` passes
- [ ] No network calls, no file access, no imports outside the Python standard library
- [ ] I did not tune this on past data and call it a result. The board will judge it.
