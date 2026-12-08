# How I developed the HYPERION models

Sushant Gaurav, BPGP 2025-27, IIM Ahmedabad. Project course with IIMA Ventures (CIIE), Imagining the Future.

This file records how the vessel risk models went from a synthetic prototype to a tested real-data result, including the runs that failed. Only the latest valid run may be quoted; earlier numbers are kept here so the path is traceable, not because they are results.

## Where it ended (run 22, 28 Nov 2026, code v1.4; code v1.5 changes only the vessel file)

| Model | Test | ROC AUC (95% CI) | Positives |
| --- | --- | --- | --- |
| Sanctions designation (12 months) | Sealed lock-box v1.2, opened once on 16 Nov 2026, pre-registered grade GOOD | 0.951 (0.915 to 0.980) | 35 |
| Sanctions designation | Rolling forward test, UK, EU and US labels, pooled | 0.927 (0.918 to 0.936) | 942 |
| Detention within 6 months | Rolling forward test, Tokyo and Black Sea MoU, pooled | 0.784 (0.753 to 0.815) | 218 |

Margin over a one-rule screen (share of port calls in watch-list jurisdictions): +0.198 for sanctions, +0.167 for detention. Labels are public proxies, not insured losses.

Still sealed: sanctions lock-box v1.4 (cutoff 1 Jul 2026, outcomes to 28 Dec 2026, opens January 2027) and the detention lock-box (15 of the 30 positives it needs).

## Phase 0: synthetic prototype (Aug to Oct 2026)

I first built a local prototype on an invented dataset of 10,000 voyages and 2,000 fictional vessels, plus a research SAR chip detector on a public image benchmark. A logistic model scored 0.645 on a vessel-grouped split; a second simulator with a stronger built-in signal gave 0.799. These numbers describe the simulator I wrote, not real risk, and I do not use them anywhere as evidence. They taught me that the hard part is the data and the test design, not the model.

## Phase 1: first real-data runs (runs 1 to 7, Nov 2026)

I moved to public records: Tokyo MoU inspections and detentions, OpenSanctions, the UK sanctions list, and AIS events from the Global Fishing Watch API.

- Runs 1 and 2 scored 0.855 and 0.885 for sanctions, but detained vessels had been force-included and company links were missed.
- Run 3 scored 0.932. It was not valid: company links from the sanctions collection exist mostly for vessels that were later investigated or designated, so they revealed the answer. Only links from inspection datasets, dated before the cutoff, are used now.
- Runs 5 and 6 (tankers, no AIS) scored 0.774, no better than age and size alone. OpenSanctions "first seen" dates were rejected as event dates: only 35% fell within 30 days of the published designation date.
- Run 7 scored 0.888 and was not valid: tonnage and age came from a file whose coverage after the cutoff revealed the outcome.

Lesson: every feature must be dated before the cutoff, and anything taken from today's registry is suspect.

## Phase 2: point-in-time AIS history (runs 8 to 12)

- Run 8 scored 0.783 with 20 test positives.
- Runs 9 and 10 scored 0.843 and were not valid: AIS events were fetched with each vessel's current identity only, so designated vessels, which change MMSI often, showed a median of 0 port visits against 23 for others. Code v0.8 fetches events for every historical AIS identity.
- Run 11 scored 0.873 (36 positives), provisional while flag history still came from today's identity record. Code v0.9 rebuilt flag and name history from AIS presence on each sample day.
- Run 12 scored 0.916 and was not valid: with cached data, about 20,000 vessels that had an identity record but no event fetch were scored, all as negatives, so "zero port visits" meant "not designated". Only fully fetched vessels are scored now.

## Phase 3: the self-audit (code v1.0 onward)

After run 12 I stopped trusting myself to catch leaks by reading reports, and wrote `hyperion/audit.py`, which runs on every result and prints a verdict at the top of each model section.

| Check | Purpose |
| --- | --- |
| A1 Source balance | Removes any source whose availability differs between positives and others |
| A2 Label shuffle | Re-runs the pipeline on shuffled labels; a leak shows as AUC well above 0.5 |
| A3 Strong single features | Any feature that alone predicts the outcome needs a stated real-world reason |
| A4 Design integrity | Every scored vessel fully fetched, equally by outcome |
| A5 Seed stability | Cross-validated AUC across random seeds |
| A6 Margin over rule | Model against a one-rule screen an underwriter could run by hand |
| A7 Fetch timing (added in v1.2.2) | Re-scores only vessels fetched on the positives' main days |

I also added, from the BMLP course: Youden and cost-based cutoffs chosen on training data, confusion matrices, a readable depth-3 tree, and variance inflation factors.

- Run 13 scored 0.879 but the audit said NOT VALID on the shuffle check alone. With 21 and 15 positives, shuffled scores of 0.349 and 0.616 were within noise; the threshold was wrong, not the model. I fixed the check (20 shuffles, analytic noise width) before opening any lock-box.
- Run 14 was caught by A4: a stale presence cache had changed the population.
- Run 15 opened the first lock-box (cutoff 1 Jan 2026): 0.615 on 7 positives, and the one-rule screen scored 0.498. Seven positives cannot separate a change in pattern from chance, so I did not claim the 0.80 target on untouched data.

## Phase 4: finding the shadow fleet (runs 16 to 18)

- Run 16 added EU designations and six more sea areas, and opened lock-box v1.1 at 0.956 with one positive. I withdrew the grade: my pre-registered rule had no minimum count, and one positive is not evidence. Every lock-box now needs at least 30 positives.
- An offline diagnosis then showed the real problem: of 766 vessels designated by the UK or EU, only 127 had ever entered my AIS frame. Global Fishing Watch has no tanker class and types most tankers as "other non-fishing", while my frame used only cargo and bunker. Every sanctions result before run 17 described cargo-typed vessels, not the shadow tanker fleet. I recorded this as a correction to runs 8 to 16.
- Code v1.2 added the other vessel classes. Positives rose from 36 to 375.
- Run 17 scored 0.916 but failed the shuffle check (0.583). A fetch-timing check showed that the gap followed which run had added a vessel, not the data, and I recalibrated A2 and added A7 before opening anything.
- Global Fishing Watch sent a rate-limit notice during run 17. I replied, and code v1.2.1 put every request through one limiter (one at a time, spaced, stop after three rate-limit replies, a cap per run). GFW confirmed the token remained valid.
- Run 18 opened lock-box v1.2: **0.951 (0.915 to 0.980) on 35 positives, grade GOOD**, with A7 unchanged at 0.951.

## Phase 5: detention within 6 months (runs 19 to 21)

The per-inspection detention model never beat an age-and-size baseline (about 0.60 to 0.66), so I parked it and built a new task: any detention within 180 days of a cutoff, for vessels in the AIS frame.

- Run 19 scored 0.765 and 0.703 in its two windows on Tokyo MoU labels.
- Run 20 added Black Sea MoU monthly detention lists (1,012 rows, 2022 to 2026) and pooled by each vessel's rank within its window: 0.792 (0.761 to 0.821), margin over the rule +0.174.
- Run 21 added Paris MoU lists, but only January to June 2024 were reachable on the rebuilt site. Detention fell to 0.769, because a source covering six months labels training rows more fully than test rows. I adopted the rule that an outcome source must cover every cutoff window evenly, and switched Paris MoU off.

## Phase 6: US designations and the satellite test (run 22, code v1.4)

- I added US designations from OFAC Recent Actions pages (page date as designation date; 1,141 dated vessel events). Positives rose to 942. The one-rule screen fell from 0.877 to 0.729, because US cases are mostly not Russian-port behaviour, while the model held at 0.927, so its margin rose to +0.198.
- The founding idea of HYPERION was a composite vessel score that fuses downstream satellite data with other layers. I tested free Sentinel-1 radar three ways, the last being radar detections not matched to AIS inside each vessel's longest loitering events at ship-to-ship transfer hubs. It added -0.002 AUC to sanctions and +0.004 to detention. Free radar cannot tie a detection to a named ship, so it stays in the vessel file as evidence and out of the score.
- I defined lock-box v1.4 for January 2027, with US labels and a full 6-month outcome window.

## Phase 7: the vessel file (code v1.5, Dec 2026)

An underwriter survey (8 responses) showed that verified history matters more to underwriters than predictions, and that known sources and plain reasons are conditions for trust. Code v1.5 reorders the vessel file: verified history first, plain reasons second, a Refer, Review or Standard band last. No model, label or audit code changed.

## What I would tell myself at the start

1. Write the audit before the model. Most of my early gains were leaks.
2. Fix the test and the grade before looking, and require enough positives to mean something.
3. A model is worth only its margin over the rule an expert would use anyway.
4. Ask the buyer what they trust before deciding what the product shows first.
