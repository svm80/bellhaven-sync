# Bellhaven CRM synchronization

Use Linux with Python 3.11+ and the standard library. The file locks require `fcntl`. Start in the extracted Bellhaven folder. See [the assessment writeup](WRITEUP.md) for results and limitations.

## Offline checks

Run `python3 -B -m unittest discover` for normal tests. If loopback sockets are unavailable, `python3 -B offline_tests.py` substitutes an in-memory HTTP transport. Both use fixtures. The socket-free suite cannot verify local connectivity.

## Authorized sandbox workflow

This source archive excludes credentials, snapshots, approvals, holds and the apply journal. **Do not replace an existing working directory or use a fresh extraction to resume writes.** Prior decisions and attempt protection depend on preserving those files in the original private workspace.

1. In an authorized environment, run `python3 daily.py` and enter the credential at the hidden prompt. This reads the directory and CRM, then stages and publishes local evidence. It never applies updates. A failed or interrupted publication blocks readers until a successful refresh if the publication marker remains.
2. Run `python3 review_app.py` and open http://127.0.0.1:8765/ locally. Compare source, candidates and before-fields. Visit /inventory for all locations. Approve or reject a pending proposal. Manual holds and ownership previews cannot authorize a write.
3. Only in the original workspace with intact history and explicit authorization for that exact change, `python3 apply_approved.py PROPOSAL_ID` runs one approved name or parent update. Review and apply are separate. A fresh comparison and read-back reduce risk. Concurrent edits remain possible. Stop and reconcile uncertain outcomes without retrying.
4. After authorized work, refresh and inspect the resulting queue and history. Keep operational files private.

## Scheduling

The two example systemd user units configure a persistent daily 03:00 local refresh. They are uninstalled. Adjust the project path and Python interpreter for the host. Provision the runtime environment file privately with mode 0600 outside the project. No scheduled job applies changes.
