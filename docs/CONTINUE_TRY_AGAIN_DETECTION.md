# Continue / Try Again Detection

## Purpose

After a profile's current Claude page is readable and has no usage-limit message, the Toolkit checks the current conversation and then performs a one-time scan of the profile's Claude chat list. It opens conversations one at a time, waits for the page to become readable and stable, and clicks only narrowly qualified in-chat Continue / Try again controls.

This feature uses Windows UI Automation and the visible Claude interface. It does not use a local AI model, an external AI API, OCR, or Claude private APIs.

## Scan sequence

1. Inspect the current conversation for an eligible action before navigating elsewhere.
2. If the current tab is not already the Claude chat list, open a separate `https://claude.ai/chats` tab and confirm that the new tab exists.
3. Wait for the chat-list heading and visible chat rows (or a clear empty-state message), then require four consecutive stable UI Automation snapshots.
4. Identify visible chat titles in the main chat-list pane. Sidebar controls and page chrome are excluded.
5. Open each unseen title one at a time. A chat title remaining in the sidebar is not proof that the conversation loaded.
6. Wait up to 180 seconds for conversation controls (composer, paused-usage banner, or usage-limit dialog) and a stable UI Automation tree.
7. Inspect the conversation and click only a qualifying action.
8. Save a title to `chat_scan_seen` only after the conversation was loaded and inspected. A chat that could not be opened, loaded, or acted on remains pending for a later retry.
9. Return to the chat list and continue through visible rows. Scroll until three consecutive idle pages show no unseen titles, or the 1000-item per-attempt safety cap is reached.
10. Mark the profile scan complete only after the end of the list is confirmed and no unresolved chat remains.

The scan is one-time per profile. It does not periodically rescan completed profiles and does not automatically discover new chats created after completion. Incomplete scans retry after 15 minutes and skip titles already saved as inspected.

## Full-load detection

Chrome UI Automation does not expose a dependable document `readyState` through this implementation. The Toolkit instead waits for the expected page controls, rejects common loading/connecting indicators, and requires the complete named-control signature to remain unchanged for four consecutive polls.

- Chat-list load timeout: 180 seconds.
- Per-conversation load timeout: 180 seconds.
- Poll interval: 0.8 seconds.
- Stable snapshots required: 4.
- Progress messages are written every 30 seconds while waiting.

If a conversation cannot be verified as loaded, it is not marked inspected and the scan does not treat it as a clear result.

## Click eligibility

### Continue

A Continue action is accepted only when:
- The normalized visible control label is exactly `Continue`.
- The control is in the main conversation pane, below the page-header area.
- Nearby UI Automation text contains a paused-usage context, including:
  - `paused when your free usage ran out`
  - `continue to pick up where claude stopped`

The separate page-header Continue button is deliberately rejected.

### Try again

A Try again action is accepted only when:
- The normalized visible control label is exactly `Try again`.
- The control is in the main conversation body.
- The control type is one of Button, Hyperlink, Text, or Custom.
- If an error-context node exists, the control must be within 180 vertical pixels of it. Without an error-context node, the exact in-chat control may qualify.

Recognized error-context terms include `something went wrong`, `there was an error`, `an error occurred`, `error generating`, `network error`, `request failed`, `unable to`, `could not`, `couldn't`, and `failed to`.

The Toolkit does not click generic page-header controls, arbitrary text, or unrelated buttons.

## Click verification and duplicate suppression

After a click call succeeds, the Toolkit waits 1.5 seconds and checks whether the same eligible action remains visible. If it disappears, the click is logged as verified. If it remains, the click is logged as unverified and is not repeated while the same action remains present. A failed UI Automation click leaves the chat pending for a later retry.

The following profile-state fields are persisted:
- `chat_scan_completed`: whether the one-time chat-list scan finished.
- `chat_scan_seen`: chat titles that loaded and were inspected.
- `chat_action_clicked`: titles/current-page key whose action was clicked while it remained present.
- `next_chat_scan_at`: retry time for an incomplete scan.

The action-click suppression list retains the latest 300 keys. The full inspected-title list is retained so a restart does not cause completed chats to be reopened.

## Logging

Human-readable messages in activity_log.txt and structured events in Diagnostics/events.jsonl distinguish:
- Chat-list readiness and timeout.
- Conversation open/load success or failure.
- Eligible Continue / Try again detection.
- Click failure, click verified, or click unverified.
- Per-chat inspection progress and final scan completion/partial status.

Logs contain chat titles for navigation/debugging. They do not store full conversation contents. Review logs before sharing them.

## Known limitations

- The scanner depends on Claude's current accessible UI structure and English labels. A website layout or accessibility-tree change may require selector updates.
- Chat titles are used as identifiers because a stable conversation ID is not exposed through the current UI Automation approach. Different conversations with identical titles can collide.
- A successful one-time scan does not include chats created later.
- The 1000-item cap applies to one scan attempt; remaining unseen chats stay pending for later attempts.
- UI Automation click success does not guarantee that Claude completed the requested continuation/retry; disappearance of the action is only a UI-level confirmation.
- Real Windows/Chrome/Claude end-to-end validation is required. Unit tests of the pure matching rules do not prove live UI compatibility.

## Integration with the sequential workflow (version 1.6.0)

This feature was developed on a separate branch from version 1.0.9 and was
merged into the current code in 1.6.0 (Phase 10). How it fits:

- It runs **inside** a profile's inspection, only after the page was verified
  readable and stable and **no usage limit** was found. A limited, unreadable or
  unverified profile never starts a chat scan.
- It is part of the current profile's turn: the next profile does not start until
  the scan finishes or stops. Scans therefore never run in parallel.
- A scan that could not finish is retried after 15 minutes from the main loop,
  one profile at a time, and only after the initial pass is complete.
- State fields (`chat_scan_completed`, `chat_scan_seen`, `chat_action_clicked`,
  `next_chat_scan_at`) are validated by `state_recovery.py` and are optional, so
  older state files remain valid.

### Focus and keyboard behaviour

Unlike launching and limit detection (which never take focus), the chat scan
needs a real click and, to close its temporary chat-list tab, a Ctrl+W keystroke
sent to that Chrome window. It calls `SetForegroundWindow` for the profile window
and restores the previously active window afterwards. The tab is only closed when
the Toolkit can confirm it is the temporary tab it opened (tab count increased and
the current tab is the chat list); otherwise it is left open. This closes a tab
normally; it never terminates a process. Expect the profile window to come to the
front briefly while its chats are scanned.
