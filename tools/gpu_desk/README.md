# GPU Desk

A small local dashboard for monitoring SSH devgpu hosts. On startup it scans host aliases from `~/.ssh/config` as `HDCharles`, opens panes for reachable hosts with tmux sessions, and selects the session with the earliest creation time on each host. It reads the optional `window.title` from VS Code's remote machine settings and polls `chg status` for every pane.

## Start

Requires Python 3 and the system OpenSSH client. From this directory run:

```sh
python3 server.py
```

Open [http://127.0.0.1:8765](http://127.0.0.1:8765). The terminal emulator is loaded from jsDelivr, so the browser needs internet access for the xterm.js assets.

The dashboard binds only to localhost. Your SSH agent/config are used by the local `ssh` client. Pick an alias in `~/.ssh/config` to create a pane.

By default, the focused pane fills the main area and the other panes sit in one compact row along the bottom. Click a pane to focus it. “Equalize panes” switches to equal-size tiles with at most four columns. It balances panes across rows and centers any shorter row (for example, six panes become two rows of three). In equalized mode, clicking a pane focuses its terminal without changing the layout. Use ‹ and › to move a pane left or right within its row, and ↑ to move it into the row above. In focused mode, ↑ promotes a thumbnail pane to the main area; moving the focused pane left or right switches to equalized layout so the new position is visible. Use the square icon to maximize a pane; click it again or use “Restore panes” to return to the previous layout.

Each pane header shows its predominant GPU model and count from `nvidia-smi`, for example `[8xH100] - tmux:0`. The pane footer shows a compact GPU summary such as `3 FREE | 4 shubhra | 1 HDCharles`. The dots represent individual GPUs: green is free, blue is reserved by you, and red is reserved by another user. Hover over a dot for that GPU’s status and owner.

Select terminal text and press **⌘C** on Mac or **Ctrl+C** elsewhere to copy it; when text is selected, Ctrl+C copies instead of sending an interrupt. The **⧉** button in each pane or floating shell also copies the current selection. The **T** button opens a separate SSH login shell for that host. Minimize the floating terminal with `−`, then click **T** again to reopen the same live shell. Use `×` to close the shell. One auxiliary terminal is visible at a time; hidden terminals remain connected until closed.

## Settings

- `GPU_DASH_PORT`: local HTTP port (default `8765`)
- `GPU_DASH_SSH_USER`: SSH username (default `HDCharles`)
- `SSH_CONFIG`: path to an alternate SSH config file (default `~/.ssh/config`)

Discovery lists every explicit SSH host alias. The “Add pane” menu includes hosts with no tmux session and hosts that are currently unreachable; it shows the VS Code window title when available and falls back to the SSH alias otherwise. Selecting a host with tmux attaches to its oldest session; selecting one without tmux opens an SSH shell. Discovery and `chg status` use noninteractive SSH; terminal panes allow SSH prompts. `chg status` is refreshed every 15 seconds for each pane. Close panes with ×.
