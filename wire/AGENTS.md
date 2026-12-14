# wire

`jbot-racing-wire`: the one definition of everything that crosses a process
boundary. Messages between clients and the racer, the binary camera frame, and
the run log the recorder writes and training reads. Pure Python 3.12 with no
dependencies, because it also runs on the JetBot. Read the root `AGENTS.md`
first.

## Modules

| Module        | What                                                                   |
| ------------- | ---------------------------------------------------------------------- |
| `codec.py`    | JSON encoding of dataclass records by `type` name, with strict decoding |
| `messages.py` | Client and racer messages, `DEFAULT_PORT`, `WS_PATH`                   |
| `frame.py`    | `Frame` and its binary WebSocket encoding; overhead pictures (`OVHD`)  |
| `runlog.py`   | Run log records, `frame_file`, `read_run`                              |

Import from the package root (`from jbot_racing_wire import Drive`).

## Use what exists

| Need                                   | Use                                              |
| -------------------------------------- | ------------------------------------------------ |
| Send or parse a client message         | `encode_client`, `decode_client`                 |
| Send or parse a racer message          | `encode_racer`, `decode_racer`                   |
| Put a camera frame on the socket       | `encode_frame`, `decode_frame`                   |
| An overhead picture on the socket      | `encode_overhead`, `decode_overhead`, `is_overhead` |
| Write a run log line                   | `encode_record`                                  |
| Read a run from disk                   | `read_run(run_dir)`                              |
| Where a recorded frame lives           | `frame_file(seq)`; `overhead_file(seq)`          |
| Tell bad input from a bug              | `WireError`: raised only for malformed input     |

## Adding a message

Add a frozen, slotted dataclass, put it in the union and the registry of its
direction, export it from `__init__.py`, and update the table in
`docs/architecture.md` and the mirror in `dashboard/src/wire/`. Field types
the codec knows: `float`, `int`, `bool`, `str`, `str | None`. Decoding refuses
missing or extra fields and non-finite floats, so a field cannot be added
without updating every sender.

## Run and test

`just wire-check` runs ruff, pyright (strict on `src`) and pytest.
