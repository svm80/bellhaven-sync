# Bellhaven · Constellation

A local review app for reconciling a senior living directory with Clipboard’s sandbox. The map shows which facilities need attention. Select a pin or open **Queue** to compare the proposed change, directory, CRM candidates and billing history. **History** retains the decision and verified result.

## Try it without credentials

Use macOS or Linux with Python 3.11+ (the file locks use fcntl). The ZIP includes a compiled interface. For a source checkout, build it once with Node 22+ and npm.

```sh
npm --prefix web ci
npm --prefix web run build
```

```sh
python3 review_app.py --demo
```

Open [practice mode](http://127.0.0.1:8766). The practice dataset and write transport are isolated in a temporary directory. Try a Dayton rename, a Toledo rejection or an Erie ownership transfer. Restarting resets practice mode. No API key is needed.

## Use the sandbox

1. Run `python3 daily.py` in the project folder. Enter the Clipboard token at the hidden prompt. This read-only job validates the directory, account pages and matching inputs before publishing two local snapshots.
2. Run `python3 review_app.py`. Open [the review app](http://127.0.0.1:8765) and connect under **Setup** before screen recording. The token remains in server memory until shutdown. **Setup → Reload saved snapshot** reads files from disk. Run the daily job again to pull new data.
3. Open **Queue**. Check the field changes, the linked directory page, candidates and billing balances. **Reject** saves a local decision. **Approve** opens a confirmation step. **Approve & write to CRM** sends the reviewed changes after fresh evidence checks. Only the server constructs write payloads.
4. Look for verified results in **History**. Confirm the record independently in Clipboard’s CRM browser. Refresh with the daily job after review. A resolved case may now be classified as matched. History still holds the original evidence.
5. Stop with Ctrl-C. Keep the same working directory for future runs. Protect the private snapshots and review_log.json, which are ignored by Git. Never put the workspace link, token or CRM files in a shared archive.

## Operations

The example systemd service and timer schedule a read-only refresh at 03:00 local time on Linux. Set the working directory, Python path and private environment file for the host. The timer is an example and is not installed. No scheduled process has a write path.

The Python service binds to loopback. It validates the host, origin, content type and per-process nonce. Use a trusted computer. The local journal serializes writes and keeps a separate entry per evidence fingerprint. An interrupted write or failed verification blocks the record and site. Inspect History, the created ID if present, and the live CRM before manually reconciling. Never repeat a create on a timeout. The API offers no atomic transaction across create and link.

## Tests and structure

```sh
python3 -B -m unittest discover
npm --prefix web run typecheck
npm --prefix web run lint
npm --prefix web run build
```

- scraper.py and crm_snapshot.py read the directory and account pages.
- candidate_report.py normalizes and ranks candidates. proposal_queue.py decides which changes are supportable.
- daily.py stages the two snapshots. publication_guard.py prevents reads during incomplete publication.
- review_app.py serves the exported Next.js interface. apply_approved.py owns the decision journal, preflight, write and read-back.
- demo.py supplies isolated fixtures. See [the matching writeup](WRITEUP.md) for judgment calls.

The UI adapts the existing SMB Constellation map, navigation and sheet design. ZIP markers are approximate and never feed the identity rules. The bundled regional map uses [US Atlas](https://github.com/topojson/us-atlas) and [zipcodes](https://github.com/davglass/zipcodes) data. See [licenses](web/public/NOTICE). For Mapbox Standard, optionally set NEXT_PUBLIC_MAPBOX_TOKEN to a public, localhost-restricted pk token before starting the server. The regular map works without it.
