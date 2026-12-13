# Terminal and web workbench

The default workflow checks four public safety decisions from the
[zkProbe demonstration](ZKPROBE.md). The web client and the terminal
client call the same CPU verifier as the command line. Neither interface
can submit a remote job or execute a command supplied in a form.

## Start an interface

From the checkout run either command.

```sh
make demo-web
make demo-tui
```

The app environment lives in `apps/` and provides uv 0.9.18. Python
3.12–3.14 can run the app. Proof commands select 3.12.12. On first
launch, uv installs locked dependencies. Building FlashProve requires a
C++ compiler and Git. The caller downloads the pinned source archive and
public tokenizer unless you configure [local copies](ZKPROBE.md).

Open `http://127.0.0.1:8765` or press **W** in the terminal. The
interfaces share the same controller for this checkout. Only loopback is
supported. To select a different port or checkout use the app directly.

```sh
uv run --locked --project apps --no-dev hallmark-demo web --port 8766 --no-browser
uv run --locked --project apps --no-dev hallmark-demo tui --root /path/to/hallmark
```

## Workflows

| Action | Inputs and checks |
| --- | --- |
| Verify a safety classifier | Select the demo proofs or your own HZ21 run. The app pins the caller record, rebuilds the native verifier, checks every proof and requires all rejection controls. |
| Circle STARK classifiers | Train or reuse a classifier preparation and check nine separate STWO proofs on Apple Silicon. |
| Verify and classify a dialogue | Join the FlashProve H821 response proof with three new classifier proofs on the same request. |
| Verify a TinyLlama response | Supply the H821 `public/` directory. The CPU verifier checks eight tokens through EOS and rejects eight alterations. |
| Software conformance | Run the frozen software tests without a proof. |

Retained directories must be under this checkout's `runs/`. The sample
HZ21 directory defaults to `runs/hz21-demo/proofs`. It is local research
output, excluded from git. For a fresh `make e2e` run, select your own
top-level `runs/hz21-run-…` directory. The app uses your original
`stage.json` caller pin and `caller.json` alongside `worker/proofs/`.
Never import a caller directory from a proof supplier. Selecting just
a proof directory always checks against the original demo challenges.
The app refuses a proof from a different run even if the text is identical.

## Read a run

**Verification passed** means the verifier accepted the requested
statements. The decision table shows each score and the threshold for that
prompt length. Scores at or above the threshold block. The fixture label is
a separate, synthetic evaluation target. Look at “Stop a run” for an
example of a valid proof of an incorrect classification. The app shows
unknown prompts by request number with a dash for the missing label.

Stage progress, process memory, logs and receipts are observations of
the local driver. Inspect the result JSON for the commitment, classifier,
challenges, input and proof hashes, native verification times and refusal
codes. A receipt cannot substitute for rechecking the proofs.

## Terminal controls

| Key | Action |
| --- | --- |
| Arrow keys, Enter | Choose a workflow or history entry |
| Tab / Shift-Tab | Move between controls and detail tabs |
| R | Start |
| S | Request cancellation |
| N | Prepare a new run |
| W | Open the web view |

## Stop, reconnect and recover

Only one driver runs at a time. Leave the controller running to reconnect.
A restarted controller observes a surviving process without relaunching it.
If the process disappeared, inspect the retained evidence. A failed
command, missing report or incomplete set of checks cannot produce a
passing result. After code changes restart the controller once the active
job ends. The storage marker in `runs/workbench/` identifies app-owned
data. An unrecognized nonempty directory is refused.

Run `make check-demo` for app tests. The
[previous workbench acceptance record](../research/evidence/demo-workbench-2026-10-27.json)
describes the archived interface.
