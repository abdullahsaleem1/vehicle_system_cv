# Testing
> This chapter shows how the quality of IVVSP was checked and what the checks found. It describes the quality assurance approach, specifies the test cases, applies black-box techniques (equivalence partitioning, boundary values, a decision table, state transitions and use cases) and white-box techniques (cyclomatic complexity, statement, decision and path coverage), and reports the performance, stress, system and regression results.

Testing was planned alongside development rather than after it. Every requirement in Chapter 2 has automated tests, every bug that was fixed received a test that reproduces it, and the measurements in this chapter were taken on the same laptop used for the demonstration, with the scripts kept in the project repository so that they can be repeated.

## Introduction to Software Quality Assurance
Software quality assurance (SQA) is the set of activities that gives confidence that software meets its requirements and is fit for use (Pressman & Maxim, 2020). It covers the process (how the software is built and reviewed) as well as the product (what is tested and measured). This section explains the approach taken in IVVSP, the levels of testing used and the environment in which the tests ran.

### Quality Assurance Approach
Four practices were followed throughout the project:

- **Requirements traceability.** Every test case refers to a functional requirement (FR-nn) or a system requirement (SR-nn), so coverage of the specification can be checked.
- **Automated tests first.** Business rules, security controls and data validation are tested automatically with pytest; the suites run in under a minute and were run before every commit.
- **Measured quality.** Performance, accuracy and scalability were measured with repeatable scripts whose raw results are stored as JSON files in docs/report/results.
- **Review and regression.** Each defect found was fixed together with a new test, so it cannot silently return.

### Levels of Testing
Testing was carried out at the four levels usually distinguished in software engineering (Sommerville, 2016), as summarised in Table {tab+1}.

Table: Levels of testing used {w=18,47,35}
| Level | What was tested | How |
| Unit | Plate normalisation, colour classification, the plate recogniser, edge queue, TOTP, rate limiter, behaviour rules | pytest unit tests (vision and behaviour suites) |
| Integration | Each API endpoint with a real PostgreSQL database, including access control and the rule engine | pytest with the FastAPI test client against a test database |
| System | Complete user journeys in the dashboard and the citizen app, connected to the real API | Manual and scripted runs in Chrome; end-to-end video processing |
| Acceptance | The system requirements SR-01 to SR-31 | Measurements and demonstrations, Section 5.9 |

### Test Environment
All tests and measurements used the environment in Table {tab+1}.

Table: Test environment {w=30,70}
| Item | Specification |
| Machine | Laptop, Intel Xeon W-10885M (8 cores, 2.4 GHz), 32 GB RAM, Windows 11 |
| GPU | NVIDIA Quadro T2000 with Max-Q design, 4 GB |
| Software | Python 3.12, PostgreSQL 17, Node.js for the clients, Chrome for the web interfaces |
| Test tools | pytest, coverage.py, the project's load generator (scripts/bench_api.py), database benchmark (bench_db.py) and backup benchmark (bench_backup.py) |
| Test data | Seeded zones, cameras, users and registry vehicles; recorded Lahore traffic video; 46 photographs of Pakistani plates; 30 voice clips; a generated table of 10 million detections |

## Test Case Specifications
Table {tab+1} specifies twenty representative test cases, one or more for each group of requirements. Each is implemented as an automated test (named in the last column) and was run against the final code; all passed.

Table: Test case specifications {w=9,9,20,20,19,23}
| TC | FR | Test case | Input / steps | Expected result | Status (test) |
| TC-01 | FR-01 | Registration requires consent | Register without accepting the privacy notice | HTTP 422; no account created | Pass (test_register_requires_consent) |
| TC-02 | FR-01 | Citizen sign-in needs the emailed code | Correct password, then the 6-digit code | Tokens only after the code | Pass (test_citizen_sign_in_needs_emailed_code) |
| TC-03 | FR-01 | Admins must set up two-factor sign-in | First sign-in of a zone admin | Authenticator set-up, then 8 recovery codes | Pass (test_required_two_factor_setup_and_sign_in) |
| TC-04 | FR-01 | Account lockout | 5 wrong passwords in a row | HTTP 429 with Retry-After; even the right password waits | Pass (test_lockout_after_repeated_wrong_passwords) |
| TC-05 | FR-02 | Live feed receives a detection | Ingest a detection while a dashboard WebSocket is open | Event arrives on the socket | Pass (test_live_websocket_receives_detection) |
| TC-06 | FR-03 | Zone create and validate | Zone with a valid and an invalid boundary | Valid saved; invalid rejected | Pass (test_zone_crud_and_validation) |
| TC-07 | FR-04 | Alert life cycle and zone scope | Acknowledge, escalate, resolve; other zone's admin tries | Status changes recorded; other zone refused | Pass (test_alert_lifecycle_and_zone_scope) |
| TC-08 | FR-05 | Full case life cycle | Open, assign, notes, evidence, review, close | Each step allowed only in order; timeline complete | Pass (test_case_full_lifecycle) |
| TC-09 | FR-06 | Link a report to a case across zones | Zone A admin links a zone B report | Refused; same-zone link accepted | Pass (test_case_link_report_and_zone_isolation) |
| TC-10 | FR-07 | Purge respects case links | Run retention purge with linked and unlinked detections | Unlinked old rows deleted; linked rows kept | Pass (test_case_linked_detection_survives_purge) |
| TC-11 | FR-08 | Audit chain detects tampering | Edit an audit row directly in the database | Verification reports the broken link | Pass (test_audit_hash_chain_detects_tampering) |
| TC-12 | FR-09 | Watchlist hit raises a high alert | Ingest a plate on the active watchlist | High-severity alert created and pushed | Pass (test_watchlist_hit_raises_high_alert) |
| TC-13 | FR-10 | Plate status shows public fields only | Citizen checks a registered plate | Status, make, colour; no owner data | Pass (test_vehicle_status_public_fields_only) |
| TC-14 | FR-12 | Suspicious report is cross-referenced | Report a plate that cameras saw recently | Report shows recent sightings to reviewers | Pass (test_suspicious_report_cross_references) |
| TC-15 | FR-13 | Stolen plate goes on the watchlist | Citizen reports a stolen plate with proof | Active watchlist entry linked to the report | Pass (test_stolen_plate_report_auto_watchlists) |
| TC-16 | FR-14 | Owner notified of a sighting | Verified vehicle is detected by a camera | Owner receives a notification | Pass (test_register_own_vehicle_and_sighting_notification) |
| TC-17 | FR-15 | Voice complaint is stored and categorised | Upload an audio complaint | Transcript and suggested category saved | Pass (test_voice_complaint_stored) |
| TC-18 | FR-16 | Low-confidence plates do not alert | Ingest a watchlisted plate with confidence below the zone threshold | Detection stored, no alert | Pass (test_low_confidence_plate_does_not_trigger) |
| TC-19 | FR-18 | Re-ID similarity search | Ingest three detections with known signatures | Most similar sighting ranked first | Pass (test_reid_similarity_search) |
| TC-20 | FR-19 | Edge sync is idempotent | Send the same batch twice | Second batch reports all duplicates; no new rows | Pass (test_edge_sync_is_idempotent) |

## Black Box Testing
Black-box testing checks behaviour against the specification without looking at the code (Myers et al., 2011). Five techniques were applied. The cases in Sections 5.3.1 to 5.3.4 are implemented in the test file tests/test_design_techniques.py, one automated test per table row, and all 50 of them pass.

### Equivalence Partitioning
Equivalence partitioning divides the inputs into classes that the system should treat the same way and tests one value from each class. Table {tab+1} applies it to the plate number, which drives FR-09, FR-10, FR-13 and FR-14, and to uploaded files.

Table: Equivalence classes for plate numbers and uploads {w=10,30,22,22,16}
| Class | Description | Representative value | Expected | Result |
| EC-1 | Valid: letters followed by digits | LEA1856 | Accepted (200) | Pass |
| EC-2 | Valid after normalisation: lower case, dash | lea-1856 | Accepted as LEA1856 | Pass |
| EC-3 | Invalid: letters only | LEA | Rejected (422) | Pass |
| EC-4 | Invalid: digits only | 1856 | Rejected (422) | Pass |
| EC-5 | Invalid: digits before letters | 1856LEA | Rejected (422) | Pass |
| EC-6 | Valid upload type | JPEG photograph | Report accepted (201) | Pass |
| EC-7 | Invalid upload type | Windows executable | Rejected (415) | Pass |
| EC-8 | Valid password: letters and digits | Abcdefg1 | Account created (201) | Pass |
| EC-9 | Invalid password: no digit / no letter | Abcdefgh / 12345678 | Rejected (422) | Pass |

### Boundary Value Analysis
Errors tend to cluster at the edges of input ranges, so boundary value analysis tests the values on and just beyond each limit. Table {tab+1} lists the boundaries tested.

Table: Boundary value analysis {w=24,26,36,14}
| Input (rule) | Boundary | Values tested and expected result | Result |
| Plate letters (1 to 4) | 4 / 5 letters | ABCD123456 accepted; ABCDE1 rejected | Pass |
| Plate digits (1 to 6) | 1 / 6 / 7 digits | L1 accepted; ABCD123456 accepted; A1234567 rejected | Pass |
| Password length (8 to 128) | 7 / 8 / 128 / 129 | 7 rejected; 8 accepted; 128 accepted; 129 rejected | Pass |
| Authenticator code (6 digits) | 5 / 6 / 7 digits | Only 6 digits accepted | Pass |
| Code age (±1 time step of 30 s) | 1 / 2 steps old | 1 step old accepted; 2 steps old refused; reused code refused | Pass |
| Wrong passwords before lockout (5) | 4th / 5th failure | 4th still answers 401 and a correct password then succeeds; 5th locks (429) | Pass |
| Files per report (0 to 5) | 0 / 1 / 5 / 6 | 0, 1 and 5 accepted; 6 rejected | Pass |
| Report description (at least 5 characters) | 4 / 5 | 4 rejected; 5 accepted | Pass |
| Vehicle year (1950 to 2100) | 1949 / 1950 / 2100 / 2101 | 1949 and 2101 rejected; 1950 and 2100 accepted | Pass |

### Decision Table Testing
Closing a case depends on three conditions: whether the case is under review, whether the user is an admin, and whether resolution notes are given. Table {tab+1} lists the rules and the response the API must give; each rule was executed as an automated test.

Table: Decision table for closing a case {w=16,14,14,14,14,14,14}
| Condition / action | R1 | R2 | R3 | R4 | R5 | R6 |
| Case is under review | Y | Y | Y | Y | N | N |
| User is zone or super admin | Y | Y | N | N | Y | N |
| Resolution notes given | Y | N | Y | N | Y | Y |
| Case closed (200) | X | | | | | |
| Notes required (422) | | X | | | | |
| Not permitted (403) | | | X | X | | |
| Transition refused (409) | | | | | X | X |
| Test result | Pass | Pass | Pass | Pass | Pass | Pass |

### State Transition Testing
The case life cycle (Section 4.9) has four states. State transition testing tried every one of the 16 possible from/to pairs, including staying in the same state. The six transitions in the design must succeed and the other ten must be refused with HTTP 409. Table {tab+1} shows the result of all 16 tests.

Table: State transition test results for a case {w=20,20,20,20,20}
| From \ To | Open | In progress | Under review | Closed |
| Open | Refused ✓ | Allowed ✓ | Refused ✓ | Allowed ✓ |
| In progress | Refused ✓ | Refused ✓ | Allowed ✓ | Refused ✓ |
| Under review | Refused ✓ | Allowed ✓ | Refused ✓ | Allowed ✓ |
| Closed | Refused ✓ | Allowed (re-open) ✓ | Refused ✓ | Refused ✓ |

The alert life cycle was tested in the same way by test_alert_lifecycle_and_zone_scope, which takes alerts through acknowledgement, escalation and resolution and checks that an admin of another zone cannot change them.

### Use Case Testing
Use case testing runs each use case's main flow and then its alternative and exception flows. Table {tab+1} shows this for four of the most important use cases; the other use cases were covered in the same way by the automated suites and by the system tests in Section 5.7.

Table: Use case test results {w=12,22,48,18}
| Use case | Flow | Scenario and observed behaviour | Result |
| UC-01 | Main | Citizen registers with consent, receives a code, enters it and lands on the home screen | Pass |
| UC-01 | Exception | Wrong code: "attempts remaining" shown; expired code: asked to request a new one | Pass |
| UC-05 | Main | Admin opens a case, assigns an officer, officer works and submits it, admin closes it | Pass |
| UC-05 | Alternative | Admin returns the case to in progress with comments; later re-opens a closed case | Pass |
| UC-05 | Exception | Officer tries to close a case: refused; closing without notes: refused | Pass |
| UC-12 | Main | Citizen reports a suspicious vehicle with photos and location; reference number shown | Pass |
| UC-12 | Exception | Report without location refused; a sixth photo is refused | Pass |
| UC-13 | Main | Citizen reports a stolen plate with proof; plate appears on the watchlist at once | Pass |
| UC-13 | Alternative | Admin rejects the report after review; the automatic watchlist entry is removed | Pass |

## White Box Testing
White-box testing uses knowledge of the code to choose tests that exercise its internal structure. Three measures were used: cyclomatic complexity to decide how many independent paths need testing, coverage measured by coverage.py while the automated suites ran, and basis path testing of a security-critical function.

### Cyclomatic Complexity
Cyclomatic complexity measures the number of linearly independent paths through a piece of code (McCabe, 1976). For a control flow graph with E edges, N nodes and P connected components it is:

$$ V(G) = E − N + 2P

For a single function it also equals the number of decisions plus one. Table {tab+1} lists the most complex functions in the back end, computed from the code with a small script that counts decision points (if, for, while, except, boolean operators and conditional expressions).

Table: Cyclomatic complexity of the most complex API functions {w=34,26,16,24}
| Function | Module | V(G) | Main reason |
| create_report | routers/citizen.py | 17 | Report type rules, files, location, auto-watchlist |
| create_complaint | routers/citizen.py | 17 | Text or voice, files, transcription, category |
| add_vehicle | routers/citizen.py | 14 | Duplicates, ownership check, document |
| change_status | routers/cases.py | 14 | Transition, role, notes, closing side effects |
| run_detection_rules | logic.py | 13 | Watchlist, clone check, owner notification |
| similar_detections | routers/detections.py | 13 | Re-ID filters and ranking |
| login | routers/auth.py | 13 | Lockout, verification, second factor |
| vehicle_status | routers/citizen.py | 12 | Registry, watchlist and report states |

All functions have V(G) of 17 or less, within the range usually considered testable, and each of the functions above has dedicated tests covering its decision outcomes.

### Statement Coverage
Statement coverage is the share of executable statements run at least once by the tests. It was measured with coverage.py while the complete API suite ran against PostgreSQL. Table {tab+1} gives the figures by module.

Table: Statement and branch coverage of the API {w=34,16,16,17,17}
<<COVTABLE>>

Overall, the API suite executes <<STMT>>% of statements, well above the 70% required by SR-25. The least covered modules are the mailer (which talks to a real SMTP server, replaced by a stub in tests) and the review and notification routers, whose remaining paths are mostly error messages. The vision unit tests cover the logic that can be tested without a GPU: plate normalisation, colour classification, the plate recogniser (79%), attribute estimation (88%) and the edge queue. The frame loop of the worker and pipeline (9% and 23%) is exercised instead by the end-to-end video runs in Section 5.5, which processed 600 to 1,772 frames per video.

### Decision Coverage
Decision (branch) coverage is the share of decision outcomes, true and false, taken at least once. coverage.py measured <<BRANCH>>% of the <<NBRANCH>> branches in the API code (Table {tab+0}), with full branch coverage of the two-factor module (mfa.py) and the configuration. Most untaken branches are defensive checks for situations that cannot be produced through the public API, such as a database error during a health check.

### Path Coverage
Basis path testing designs one test for each independent path. It was applied to mfa.verify, the function that accepts or refuses an authenticator code, because a mistake there would weaken sign-in for every administrator. Its control flow graph has 12 nodes and 18 edges, so V(G) = 18 − 12 + 2 = 8, and eight basis paths must be tested. (The automatic count in Table {tab-1} would give 7, because it does not count the loop inside the digit filter.) Table {tab+1} lists the paths and the tests that exercise them.

Table: Basis paths of mfa.verify {w=8,52,26,14}
| Path | Route through the function | Test input | Result |
| B1 | Empty code: filter loop ends at once, length check fails, return none | "" | Pass |
| B2 | Code with a non-digit removed, length check fails | "12a45" (5 digits) | Pass |
| B3 | Six digits, no previous step, matches the first window step | Code from 30 s earlier | Pass |
| B4 | Six digits, matches the current step after one miss | Current code | Pass |
| B5 | Six digits, no step matches, loop ends, return none | Code from 60 s earlier | Pass |
| B6 | Previous step given; steps up to it are skipped and the remaining step does not match, return none | Current code replayed | Pass |
| B7 | Previous step given, earlier steps skipped, later step matches | Next sign-in after a used code | Pass |
| B8 | Previous step given but older than the window, first step matches | Code after a long gap | Pass |

The paths are covered by test_bva_totp_code_length_and_clock_drift, test_totp_matches_rfc6238_vector (which checks the implementation against the published RFC 6238 test vector) and test_required_two_factor_setup_and_sign_in. Statement and branch coverage of mfa.py are both 100%.

## Performance Testing
Performance testing measured how fast the system responds under normal conditions and how accurate its AI components are. Each measurement can be repeated with the scripts named in Section 5.1.3.

### Vision Pipeline Speed
The full pipeline was timed on 600 frames of a 1080p recording of Lahore traffic (lahore_chowk_a.mp4). Table {tab+1} breaks the time down by stage.

Table: Vision pipeline timing on a 1080p video (Quadro T2000, 4 GB) {w=52,16,16,16}
| Stage | Mean (ms) | Median (ms) | 95th pct (ms) |
| Full pipeline per frame | 44.7 | 35.6 | 72.0 |
| Vehicle detection and tracking (YOLO11m + ByteTrack) | 31.4 | 31.4 | 32.3 |
| Plate detection on the full frame (1280 pixels) | 21.5 | 21.5 | 22.7 |
| Plate detection per vehicle crop | 12.6 | – | – |
| Plate reading per plate (ensemble) | 38.4 | – | – |
| Re-ID appearance signature per vehicle | 13.7 | – | – |

The pipeline runs at 22.4 frames per second and uses at most 247 MB of GPU memory, so it meets SR-07 (at most 200 ms per frame) with a wide margin. Plate detection and reading run only on tracks that still need a confident plate, which is why the per-frame mean is far below the sum of the stages.

### Plate Reading Accuracy
Plate reading was the weakest part of the first prototype, so it was measured carefully. Forty-six photographs of Pakistani plates were read by three configurations: the original EasyOCR reader, the team's trained recogniser alone and the final ensemble. Table {tab+1} and Figure {fig+1} show the results.

Table: Plate reading accuracy on 46 photographs {w=28,18,18,18,18}
| Reader | Exact plates | Characters correct | Unreadable | ms per image |
| EasyOCR only (before) | 21 (45.7%) | 68.1% | 12 | 135 |
| Trained recogniser only | 28 (60.9%) | 71.6% | – | 38.1 |
| Ensemble (final) | 44 (95.7%) | 99.1% | 0 | 151.9 |

![Plate reading accuracy before and after the improvement](../../diagrams/results/plates_before_after.png){w=140}

The two remaining errors were near misses: LWK5850 was read as LHK5856 on a blurred photo, and LEA8999 as LEA8929. On video, the slideshow test of 20 known plates found 15 (up from 4 before the improvement), and on the two real Lahore junction recordings the system reported 217 and 168 vehicles with 8 and 12 readable plates; most vehicles in those recordings are too far from the camera for their plates to be legible, which is exactly the situation that type, colour and Re-ID are designed to cover.

### Voice Complaint Transcription
Thirty recorded English complaints were transcribed by faster-whisper (small model, CPU, 8-bit). The word accuracy was 92.7% (word error rate 7.3%), the category suggested from the transcript matched the intended category in 26 of 30 clips (86.7%), and each clip took 4.45 seconds on average. This meets SR-20 (at least 85% word accuracy). The clips were synthesised English speech; testing with recorded Urdu speech is listed as future work.

### Response Times of the Interfaces
The dashboard's sign-in page, served by the development server with an empty browser cache, showed its first content after a median of 968 ms over five loads (SR-08: at most 3 s). A citizen's plate check through the API took a median of 8.3 ms and at most 17.7 ms over 90 requests (SR-10: at most 5 s).

### API Under Normal Load
The load generator simulated users who call a realistic mix of dashboard and app endpoints and pause for two seconds between calls. The API and PostgreSQL ran on the same laptop as the generator, which makes the figures conservative. Table {tab+1} and Figure {fig+1} show the results.

Table: API under normal load (2 s think time) {w=20,16,16,12,12,12,12}
| API processes | Users | Requests per s | Median (ms) | 95th pct (ms) | 99th pct (ms) | Errors |
| 4 | 100 | 41.9 | 14.5 | 28.7 | 40.9 | 0% |
| 4 | 500 | 205.1 | 29.5 | 69.4 | 97.6 | 0% |
| 1 | 100 | 42.1 | 16.9 | 45.8 | 72.5 | 0% |
| 1 | 500 | 143.6 | 911.1 | 1181.1 | 2114.8 | 0% |

![API response time under load with one and four worker processes](../../diagrams/results/api_load.png){w=140}

With four worker processes, 500 concurrent users were served at 205 requests per second with a 95th-percentile response of 69 ms and no errors, meeting SR-09. A single process could not keep up at 500 users, which confirms that the design scales out by adding processes (SR-22).

### Database at Scale
To check SR-23, the detections table was filled with 9,994,006 generated detections (3,874 MB including indexes), and the main queries were timed before and after the indexing work. Table {tab+1} and Figure {fig+1} show the medians of five runs.

Table: Query times on 10 million detections, before and after indexing {w=52,16,16,16}
| Query | Before (ms) | After (ms) | Within 500 ms |
| Exact plate search | 48,394 | 50.6 | Yes |
| Partial plate search (5 characters) | 1,838 | 103.0 | Yes |
| Newest 25 detections (dashboard default) | 291.6 | 32.8 | Yes |
| Vehicle type and colour filter | 1,384 | 129.3 | Yes |
| Zone, last 24 hours | 16.5 | 50.3 | Yes |
| Vehicle travel path, 30 days | 12.7 | 16.6 | Yes |
| Overview statistics | 108.8 | 89.6 | Yes |
| Detections time series, 24 h | 51.3 | 54.3 | Yes |
| Hotspots | 8.8 | 7.3 | Yes |
| Breakdown by vehicle type, 7 days | 880.2 | 791.2 | No |
| Ingest one detection with rules | 11.3 | 9.8 | Yes |

![Query times on 10 million detections before and after indexing](../../diagrams/results/db_scale.png){w=145}

Ten of the eleven operations meet the 500 ms target; the exact plate search, the most frequent investigative query, became almost a thousand times faster. The seven-day breakdown by vehicle type still takes about 0.8 s because it must count every detection in the week; it is shown on the statistics page only, and a pre-computed daily summary is listed as an improvement in Chapter 9.

### Backup and Recovery
A full backup of the 10-million-row database produced a 648 MB file in 65 seconds, and a restore with four parallel jobs took 130 seconds; the row counts of every table matched afterwards. Recovery therefore takes minutes, far within the four-hour target of SR-18.

## Stress Testing
Stress testing pushes the system beyond its expected load to find its breaking point and to see how it fails. The same endpoints were called with no pause between requests, so every simulated user keeps the server permanently busy. Table {tab+1} shows the results.

Table: API stress test (no think time) {w=20,16,16,12,12,12,12}
| API processes | Users | Requests per s | Median (ms) | 95th pct (ms) | 99th pct (ms) | Errors |
| 4 | 1 | 99.2 | 9.8 | 15.9 | 17.1 | 0% |
| 4 | 100 | 323.6 | 251.2 | 685.1 | 1,082 | 0% |
| 4 | 500 | 117.6 | 1,101.8 | 30,329 | 30,495 | 6.52% |
| 1 | 1 | 102.6 | 9.6 | 15.6 | 17.2 | 0% |
| 1 | 100 | 161.1 | 577.1 | 695.2 | 967.7 | 0% |
| 1 | 500 | 158.0 | 2,894 | 3,165 | 4,498 | 0% |

The highest throughput was 323.6 requests per second with four processes and 100 users. At 500 non-stop users the four-process configuration passed its breaking point: 243 requests (6.52%) waited longer than the 30-second client timeout and throughput fell. The single-process run degraded more gracefully (slower but without errors). Because the four-process run fails while the single process does not, the likely limit is contention for database connections rather than CPU, and production deployment should place a connection pooler in front of PostgreSQL and cap the number of concurrent requests per process. Note that 500 users with no pause is far more demanding than 500 real users, who generate the load shown in Table {tab-2}. The API's rate limit (100 requests per minute per address, SR-15) also protects against such floods in practice; it was raised for this test so that the server itself could be measured.

## System Testing
System testing checked complete journeys through the running system: the API, the database, the vision service, the dashboard and the citizen app together. Table {tab+1} lists the scenarios that were executed in Chrome against the real API (no mocks); the screenshots in Chapter 8 were captured during these runs.

Table: System test scenarios {w=8,52,26,14}
| ST | Scenario | Components | Result |
| ST-01 | Video is processed live; detections, snapshots and plates appear on the dashboard's camera wall and stream | Vision worker, API, dashboard | Pass |
| ST-02 | A watchlisted plate passes a camera; a high alert appears in the alert queue and on the dashboard | Vision, rules, alerts, WebSocket | Pass |
| ST-03 | Super admin signs in with password and authenticator code and opens every module | Auth, two-factor, dashboard | Pass |
| ST-04 | Citizen registers with consent, receives the emailed code and signs in | App, auth, mailer | Pass |
| ST-05 | Citizen checks clear, stolen and unregistered plates and sees the right status for each | App, registry, watchlist | Pass |
| ST-06 | Citizen reports a suspicious vehicle and a stolen plate with photos; both appear in the zone admin's review queue | App, uploads, review | Pass |
| ST-07 | Zone admin opens a case from the stolen plate report and assigns an officer; the officer sees it in My Cases | Dashboard, cases, notifications | Pass |
| ST-08 | Citizen files a traffic complaint and follows its status under Track reports | App, complaints | Pass |
| ST-09 | Citizen registers a vehicle; it shows as pending until an admin verifies it | App, vehicles, review | Pass |
| ST-10 | The edge camera runs with a simulated 60 s outage: 49 detections were queued locally, uploaded in one batch when the link returned, and all 166 detections of the run arrived with 0 duplicates and 0 errors | Edge agent, sync endpoint | Pass |
| ST-11 | Database backup is taken and restored on a fresh instance; all row counts match | PostgreSQL tools | Pass |
| ST-12 | Repeated wrong passwords lock the account; the super admin unlocks it | Auth, users | Pass |

System testing also found real defects, all of which were fixed before this report: photo uploads from the web version of the app arrived empty, adding a vehicle failed when make and model were left blank, a pending vehicle's sightings appeared as an error instead of a status, the System Health card showed a meaningless "updated" time before its first reading, and a dropdown field nested one button inside another on the web build.

## Regression Testing
Regression testing re-runs existing tests after every change, to make sure that a fix in one place has not broken something elsewhere. All automated suites were run after every change and again for this report. Table {tab+1} shows the final run.

Table: Final regression run of all automated suites {w=34,36,10,10,10}
| Suite | Scope | Tests | Failed | Time (s) |
<<REGROWS>>

All <<TOTAL>> tests pass. The behaviour suite tests the Model 2 rules (wrong-way driving, stopped vehicles and hard braking) that feed the anomaly alerts.

## Results Against the System Requirements
Table {tab+1} brings the results together and checks each system requirement from Chapter 2. "Met" means it was measured or demonstrated on the test bench; "Deployment" means it depends on how the system is installed at a site and could not be measured on a laptop.

Table: Verification of the system requirements {w=9,45,30,16}
| ID | Requirement (short) | Evidence | Status |
| SR-07 | Vision ≤ 200 ms per 1080p frame | 44.7 ms mean (Section 5.5.1) | Met |
| SR-08 | Dashboard first view ≤ 3 s | 0.97 s first paint | Met |
| SR-09 | 500 users, 95th pct ≤ 500 ms | 69.4 ms, 0% errors | Met |
| SR-10 | Plate status ≤ 5 s | 8.3 ms median | Met |
| SR-11 | TLS 1.2+ | Reverse proxy configuration | Deployment |
| SR-12 | bcrypt cost ≥ 12 | test_bcrypt_cost_default_is_12 | Met |
| SR-13 | No cross-role or cross-zone access | Zone isolation and role tests | Met |
| SR-14 | Token lifetimes, revocation, two-factor | Token and two-factor tests | Met |
| SR-15 | Rate limit 100 per minute, HTTP 429 | test_rate_limit_middleware_returns_429 | Met |
| SR-16 | 99.5% uptime | Requires a production host | Deployment |
| SR-17 | No loss or duplicates after outage | Edge queue and sync tests, ST-10 | Met |
| SR-18 | Daily backup; restore ≤ 4 h | Nightly backup job; restore 130 s | Met |
| SR-19 | New citizen reports within 5 min | Not timed with external users | Not measured |
| SR-20 | Speech ≥ 85% word accuracy | 92.7% (English clips) | Met |
| SR-21 | Searchable in-app help | Help & Guide module | Met |
| SR-22 | Scale out without design changes | 1 to 4 processes, Section 5.5.5 | Met |
| SR-23 | Queries ≤ 500 ms at 10 M rows | 10 of 11 operations | Partly met |
| SR-24 | New zone from the UI | Zones & Devices screen | Met |
| SR-25 | ≥ 70% statement coverage | <<STMT>>% (API) | Met |
| SR-26 | OpenAPI documentation of every endpoint | test_openapi_documents_all_routes | Met |
| SR-27 | Health metrics every 30 s | System Health card, test_stats_and_health | Met |
| SR-28 | Android, iOS and web | Expo build; web version tested | Met |
| SR-29 | Scripted installation | init_env.py, init_db.py, seed.py and start_api.ps1 | Met |
| SR-30 | AES-256 for personal data | test_pii_encrypted_at_rest | Met |
| SR-31 | Scheduled deletion | Purge tests, TC-10 | Met |

## Chapter Summary
IVVSP was tested at unit, integration, system and acceptance level. Twenty specified test cases, 50 black-box design cases and twelve system scenarios all passed, and the final regression run of <<TOTAL>> automated tests had no failures. The API reached <<STMT>>% statement and <<BRANCH>>% branch coverage. Performance testing showed real-time video processing at 22.4 frames per second, 95.7% exact plate reading, 69 ms response at 500 users and sub-second queries over ten million detections, while stress testing located the breaking point in the database connection pool. Twenty-two of the twenty-five measurable system requirements were met, one was partly met and the remaining items depend on the production deployment.
