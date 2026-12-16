# 0007 — A private delivery trial for military mission8

## Context

Stronghold applies the first special action in its military campaign.
Loading the same records as a standalone invasion consumes the trigger
without collecting the ale or scheduling help. In Crusader a subsequent
loss of stock can also remove progress toward victory. The
[map porting guide](../SH1DE_MAP_PORTING.md#mission8-delivery-and-final-invasion)
records the controls and the remaining gaps.

## Decision

Keep this trial specific to the importer. Normal builds exclude the adapter
and its newer APIShared dependency. The private build uses
`-p:EnableAleDeliveryPilot=true` with APIShared 0.87 and needs imported
campaigns enabled. The `Campaigns` setting `PreparedAleDeliverySha256`
defaults to empty. A local trial can opt in with the exact lowercase hash
of a prepared output map. The verified manifest entry must be named
`mission8`. Each trial needs an isolated test profile.

Only an admitted standalone player-one attempt with the verified input
still open can act. Tick notifications queue one Unity observation at
a time. Unity tries the engine monitor without waiting, checks the same
native world and attempt, and rechecks after operations. An ended attempt
loses its observer even if queued work is still pending. Passive save
callbacks do not modify the game.

The observer must see the original trigger pending before witnessing it
spent. It matches complete records because the game moves spent invasions.
It verifies physical storage, requests a single 20-ale withdrawal and
checks all balances including gold. The six date changes must each read
back exactly. Applying the final win row once removes only its inventory
requirement, leaving the invasion condition intact. No code in this trial
awards mission credit. The existing campaign outcome handler retains that
responsibility.

### A save made before the charge

Crusader can save a consumed trigger before Unity handles the payment.
The trial captures evidence only while the same campaign attempt is
waiting and the native trigger has just fired. The save callback never
withdraws goods. The pending entry contains the four-byte map tick and a
SHA-256 digest of the format identifier, campaign marker, tick, calendar,
physical balance and the full 25-row event table. The digest checks
consistency. It cannot authenticate files against intentional edits.

The optional build stores this entry and the existing resume marker in
one APIShared record with version and minimum reader set to 2. A version
1 reader cannot adopt that record for campaign progress. With no pending
payment the writer requests version 1 when it can safely omit the extra
entry. It preserves unfamiliar entries without forcing a downgrade.
Ordinary builds still write and read version 1.

On cold load, the path, session and stopped native tick must match before
the trial accepts a receipt. On Unity the campaign binding, stock, date
and every event word must still match. An absent or stale receipt cannot
turn a spent event into a charge. A restart never inherits the receipt.
Once payment starts, no callback may issue or authorize a second payment.

### Reinforcement orders in the unattended test

The private driver separately opts into issuing two group orders. Batch
mode is required because the SDK cannot rule out queued player input.
The interactive trial does not issue movement orders. The driver must
still establish actual movement after the SDK accepts a request.

The observer checks the paid win condition and all six scheduled records.
It normally queues a Unity observation every 16 simulation ticks.
After recording the existing roster in the preceding month, the batch
trial can request a read on each tick until the attempt ends. There
is still only one pending callback. Simulation callbacks read the
sampling flag and request dispatch. All game access and commands stay
on Unity under the engine monitor. The final `LF_ESCORT` line records
the observed month, expected month, first and latest preceding ticks,
arrival and decision ticks, and the number of busy monitor attempts.

The observer needs
two observations on distinct ticks, with the first within 32 ticks of
the last pre-arrival sample and the second within 48 ticks of that same
sample and no more than 32 ticks after the first. It rechecks both
groups, every identity, ownership, selection
and idle state before issuing orders. A missed window, an already spawned
group on load, or an interrupted pair ends the attempt without retry.
The destination at (353, 427) is a tested approximation near the keep.
The original campaign's exact order and formation have yet to be matched.

## Alternatives and limits

A market sale changes gold. Retaining a live inventory test after delivery
requires the player to brew the same goods again. Updating only dates can
leave the newly scheduled wave behind a spent event. The trial rejects
these approaches.

The game offers no transaction spanning the charge and six date writes.
An exception stops further attempts. Some native changes may have already
taken effect. Preserve an earlier save for recovery. A save during a
partial write or when the engine monitor is busy can lack evidence for
recovery. The trial leaves such a spent trigger alone. There is no change
to the public API or the native map format.

## Verification

The core tests exercise rollover, reentry, reordered events, reload,
insufficient stock and partial failures. Private tests compare native
editor output and cold-restored saves, and replay captured data through
the production observer with simulated services. A silent full-game
[save and reload](../SH1DE_MAP_PORTING.md#a-pending-mission8-payment-after-reload)
verified the pending receipt, single withdrawal and six scheduled dates.
The test deliberately delayed one callback to capture the pending state.
A second [save and retry](../SH1DE_MAP_PORTING.md#full-game-victory-in-mission8)
verified that the full game recognized the completed delivery after
defeat, kept the remaining inventory and credited victory once.
The player supplied the movement orders. Automatic travel still
needs full-game verification before release.
