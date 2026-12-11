# Jarvis release checks

Run `bash scripts/check-release.sh` from the project before publishing a new Mark. GitHub runs the same checks on macOS and only creates the release after they pass. The checks cover command routing, WhatsApp window recovery and follow-ups, Music transport, and both native builds. Add a regression test for a confirmed bug when it can be reproduced without personal data.

Use the candidate build on the Mac to verify integrations affected by the change. Run a short smoke test of the main controls before release.

- Open the overlay from the menu bar and keyboard. Submit a typed question, try wake word and push-to-talk, and interrupt speech with Escape.
- Start an ordered Music playlist, play a named track, queue another track, and try next, previous, pause and resume. Check the actual track and queue in Music.
- Prepare an exact WhatsApp chat with its window closed and verify focus stays with the current app. Check message and reply behavior with a permitted test recipient or mocked send. Mark the live path unverified if no live test is possible.
- Check a timer after dismissing the overlay. Verify native Reminders or Calendar only when the candidate affects scheduling or the integration can be tested with disposable entries.
- When affected, verify screen permissions, Work Focus and external services on a configured Mac. Use non-destructive test paths for account, lock and power controls.

Record what passed, what was mocked and what remains unverified in the local release spreadsheet. Resolve confirmed regressions before publishing. GitHub's automated checks do not have access to the Mac's logged-in apps, permissions or models.

## Local installation

Apply local releases to the existing `/Applications/Jarvis.app`. Keep its embedded overlay inside that bundle. Stage builds in temporary directories and clean them up on exit. Keep release history in Git and the release spreadsheet. Do not archive unpacked app bundles in `dist/` or `dist/releases/`. After updating, verify the installed signature and version, relaunch the Applications copy, and check for duplicate standalone bundles.
