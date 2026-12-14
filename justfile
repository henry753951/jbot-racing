set shell := ["bash", "-euo", "pipefail", "-c"]

default:
    @just --list

# Install every package's environment.
setup:
    cd wire && uv sync
    cd racer && uv sync
    cd station && uv sync
    cd track && uv sync
    cd dashboard && bun install
    just ios-project

# Build the dashboard into dashboard/dist, which the racer serves at /.
dashboard-build:
    cd dashboard && bun run build

# Serve the dashboard on http://localhost:5173 with hot reload, proxying /ws to a racer on :8770.
dashboard-dev:
    cd dashboard && bun run dev

# Run the racer on this machine with a simulated camera and motors; dashboard at http://localhost:8770/ once built.
racer-dev *args:
    cd racer && uv run jbot-racer --sim {{args}}

# Build the dashboard, copy it with wire/, racer/, calibration/ and the onboard pilot (station/, track/; track/runs stays) to a JetBot and install them, e.g. `just racer-deploy jetbot@192.168.0.162`; a racer running as the service restarts on the new code.
racer-deploy host: dashboard-build
    ssh {{host}} 'mkdir -p jbot-racing/dashboard'
    rsync -az --delete --exclude .venv --exclude __pycache__ --exclude '.*_cache' --exclude .DS_Store --exclude var --exclude runs wire racer calibration station track {{host}}:jbot-racing/
    rsync -az --delete dashboard/dist/ {{host}}:jbot-racing/dashboard/dist/
    ssh {{host}} 'export PATH="$HOME/.local/bin:$PATH" && (cd jbot-racing/track && uv sync --no-dev --locked) && cd jbot-racing/racer && uv sync --no-dev --locked && if systemctl --user cat jbot-racer > /dev/null 2>&1; then systemctl --user try-restart jbot-racer; fi'

# Make the racer a service on a JetBot that starts on boot and after a crash, with these options, e.g. `just racer-install jetbot@IP --max-duty 0.6`. Once, after the first racer-deploy.
racer-install host *args:
    ssh {{host}} 'mkdir -p ~/.config/systemd/user && cp jbot-racing/racer/deploy/jbot-racer.service ~/.config/systemd/user/ && loginctl enable-linger && echo "RACER_ARGS={{args}}" > jbot-racing/racer.env && systemctl --user daemon-reload && systemctl --user enable jbot-racer'
    just racer-start {{host}}

# Run the racer on a JetBot in the foreground, stopping the service meanwhile (Ctrl+C stops it and the motors; `just racer-start` brings the service back).
racer-run host *args: (racer-stop host)
    ssh -t {{host}} 'cd jbot-racing/racer && .venv/bin/jbot-racer {{args}}'

# (Re)start the racer service on a JetBot. With options, they replace the saved ones in racer.env, e.g. `just racer-start jetbot@IP --max-duty 0.6`.
racer-start host *args: (racer-stop host)
    ssh {{host}} 'cd jbot-racing && if [ -n "{{args}}" ]; then echo "RACER_ARGS={{args}}" > racer.env; fi && systemctl --user start jbot-racer && sleep 6 && cat racer.env && systemctl --user is-active jbot-racer && tail -n 4 racer/var/racer.log'

# Stop the racer on a JetBot until the next racer-start or boot; SIGTERM stops the motors and closes the camera first.
racer-stop host:
    ssh {{host}} 'systemctl --user stop jbot-racer 2>/dev/null; pkill -TERM -f "^$HOME/jbot-racing/racer/.venv/bin/python" ; for i in $(seq 10); do pgrep -f "^$HOME/jbot-racing/racer/.venv/bin/python" > /dev/null || exit 0; sleep 1; done; echo "racer did not stop" >&2; exit 1'

# Follow the racer's log on a JetBot.
racer-log host:
    ssh {{host}} 'tail -n 30 -f jbot-racing/racer/var/racer.log'

# Run the station CLI, e.g. `just station --racer ws://192.168.0.162:8770/ws snap`.
station *args:
    cd station && uv run jbot-station {{args}}

# Run the road-following CLI, e.g. `just track --racer 192.168.0.162 follow --seconds 30`.
track *args:
    cd track && uv run jbot-track {{args}}

fmt:
    for package in wire racer station track; do (cd $package && uv run ruff format && uv run ruff check --fix); done
    cd dashboard && bun run format && bun run lint --fix
    cd ios && swiftformat .

lint:
    cd wire && uv run ruff format --check && uv run ruff check && uv run pyright
    cd racer && uv run ruff format --check && uv run ruff check && uv run pyright && uv run lint-imports
    cd station && uv run ruff format --check && uv run ruff check && uv run pyright
    cd track && uv run ruff format --check && uv run ruff check && uv run pyright
    cd dashboard && bun run typecheck && bun run lint && bunx prettier --check .
    cd ios && swiftformat --lint .

wire-check:
    cd wire && uv run ruff format --check && uv run ruff check && uv run pyright && uv run pytest -q

racer-check:
    cd racer && uv run ruff format --check && uv run ruff check && uv run pyright && uv run lint-imports && uv run pytest -q

station-check:
    cd station && uv run ruff format --check && uv run ruff check && uv run pyright && uv run pytest -q

track-check:
    cd track && uv run ruff format --check && uv run ruff check && uv run pyright && uv run pytest -q

dashboard-check:
    cd dashboard && bun run check

# Generate ios/JBotRacing.xcodeproj from ios/project.yml.
ios-project:
    cd ios && xcodegen generate --quiet

# Lint, build the app and run the RacingKit tests on an available iPhone simulator.
ios-check: ios-project
    #!/usr/bin/env bash
    set -euo pipefail
    cd ios
    swiftformat --lint .
    devices=$(xcrun simctl list devices available)
    device=$(grep -m1 -E '^ +iPhone [0-9]+ Pro \(' <<<"$devices" || grep -m1 -E '^ +iPhone' <<<"$devices")
    simulator=$(grep -oE '[0-9A-F-]{36}' <<<"$device")
    xcodebuild test -project JBotRacing.xcodeproj -scheme JBotRacing -destination "platform=iOS Simulator,id=$simulator" -quiet

check: wire-check racer-check station-check track-check dashboard-check ios-check
