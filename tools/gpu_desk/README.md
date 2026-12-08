# GPU Desk

A small local dashboard for monitoring tmux sessions of SSH GPU servers. GPU Desk reads host aliases from your local OpenSSH configuration, attaches to tmux sessions, and polls `chg status` for GPU reservations. It does not require GPU server names to be hardcoded in the app.

## Getting started for a new user

### What you need

- A macOS or Linux computer (Windows users can run it under WSL).
- Python 3.9 or newer and the local OpenSSH `ssh` client.
- A browser with internet access to load xterm.js from jsDelivr (primarily tested on firefox).
- SSH access to the GPU servers, with your key available to `ssh`/`ssh-agent`.
- On each remote server, `tmux` for attaching to an existing task, and `chg status` available in a non-interactive SSH command. `nvidia-smi` is needed for the GPU model/count label; reservation dots come from `chg status`.

### Configure SSH aliases

GPU Desk uses your own SSH aliases. An alias can be any convenient name; `HostName` points it at the actual server. For example, add entries like these to `~/.ssh/config` (replace the example names and paths with your site's values):

```sshconfig
Host gpu-lab-a
    HostName gpu-a.cluster.example.org
    User alice

Host gpu-lab-b
    HostName gpu-b.cluster.example.org
    User alice
```

The app discovers concrete aliases from `Host` lines, including aliases in `Include` files. A wildcard-only entry such as `Host gpu-*` does not tell the app which specific servers to list; add explicit aliases for the servers you want to monitor. The app can use an alternate config file by setting `SSH_CONFIG`; that file is used both to discover aliases and for SSH connections.

By default, the app passes `-l HDCharles` to SSH, which overrides `User` values in the config. If your remote account is different, set `GPU_DASH_SSH_USER` to that account before launch—even if the config already has a `User` line:

```sh
export GPU_DASH_SSH_USER=alice
```

The app uses this account for every host and to identify reservations that belong to you, so all monitored hosts should use the same remote account. If your SSH config is not at `~/.ssh/config`, set its path too:

```sh
export SSH_CONFIG="$HOME/.ssh/my-gpu-servers.conf"
```

Before starting GPU Desk, test an alias using the same config file and remote account. With the default config, run `ssh -l "${GPU_DASH_SSH_USER:-HDCharles}" gpu-lab-a`; with an alternate config, run `ssh -F "$SSH_CONFIG" -l "${GPU_DASH_SSH_USER:-HDCharles}" gpu-lab-a`. Accept the server's host key and make sure any key passphrase is available through your agent. Host discovery runs SSH in batch mode, so it cannot stop to ask for a password or host-key confirmation. If `chg` is installed outside the non-interactive shell's `PATH`, update the remote shell setup so SSH commands can find it.

### Start GPU Desk

From the GPU Desk directory, run:

```sh
python3 server.py
```

Then open [http://127.0.0.1:8765](http://127.0.0.1:8765). The server binds only to localhost. Keep the Python process running while using the dashboard; press Ctrl+C in that terminal to stop it.

At startup, GPU Desk opens a pane for each reachable alias with a tmux session and attaches to that host's oldest session. Aliases without a tmux session or that are currently unreachable remain available under **Add pane**; a host without tmux opens a regular SSH shell. No VS Code installation is required. If the remote VS Code settings file exists, its `window.title` is used as the pane label; otherwise GPU Desk displays the SSH alias.

## Using the dashboard

The **On startup** selector in the header chooses which hosts are connected after a page refresh. **tmux sessions** is the default and opens reachable aliases that already have tmux sessions. **all SSH hosts** attempts every explicit alias in your SSH config; it attaches to tmux when a session exists and opens an SSH shell otherwise. Unreachable hosts are attempted too and may show connection errors. The choice is saved in this browser profile and applies on the next refresh.

By default, the focused pane fills the main area and the other panes sit in one compact row along the bottom. Click a pane to focus it. “Equalize panes” switches to equal-size tiles with at most four columns. It balances panes across rows and centers any shorter row (for example, six panes become two rows of three). In equalized mode, clicking a pane focuses its terminal without changing the layout. Use ‹ and › to move a pane left or right within its row, and ↑ to move it into the row above. In focused mode, ↑ promotes a thumbnail pane to the main area; moving the focused pane left or right switches to equalized layout so the new position is visible. Use the square icon to maximize a pane; click it again or use “Restore panes” to return to the previous layout.

Each pane header shows its predominant GPU model and count from `nvidia-smi`, for example `[8xH100] - tmux:0`. The pane footer shows a compact GPU summary such as `3 FREE | 4 shubhra | 1 alice`. The dots represent individual GPUs: green is free, blue is reserved by you, and red is reserved by another user. Hover over a dot for that GPU’s status and owner. `chg status` refreshes every 15 seconds.

On Mac, use **Option-drag** to select text in tmux; use **Shift-drag** on other systems. Press **⌘C** on Mac or **Ctrl+C** elsewhere to copy the recent selection, including after the terminal highlight disappears. Paste with **⌘V**. The **⧉** button copies the current or recent selection. The **T** button opens a separate SSH login shell for that host. Minimize the floating terminal with `−`, then click **T** again to reopen the same live shell. Use `×` to close the shell. One auxiliary terminal is visible at a time; hidden terminals remain connected until closed.

## Settings

- `GPU_DASH_PORT`: local HTTP port (default `8765`).
- `GPU_DASH_SSH_USER`: remote SSH account used for all hosts and for identifying your GPU reservations (default `HDCharles`).
- `SSH_CONFIG`: optional path to the OpenSSH config file used for alias discovery and SSH connections (default `~/.ssh/config`).

The dashboard runs on your own computer and uses its SSH agent/config; it does not install software or change GPU reservations on the remote servers.
