# Testing
> This chapter shows how the quality of IVVSP was checked and what the checks found. It describes the quality assurance approach, specifies the test cases, applies black-box techniques (equivalence partitioning, boundary values, a decision table, state transitions and use cases) and white-box techniques (cyclomatic complexity, statement, decision and path coverage), and reports the performance, stress, system and regression results.

Testing was planned alongside development rather than after it. Every requirement in Chapter 2 has automated tests, bugs that were fixed received a test that reproduces them where one could be written, and every measurement was made with a script kept in the project repository, so that it can be repeated. The project was measured twice: during development on the team's laptop, and again in its final version on a server without a graphics card. Each table says which machine it comes from.

## Introduction to Software Quality Assurance
Software quality assurance (SQA) is the set of activities that gives confidence that software meets its requirements and is fit for use (Pressman & Maxim, 2020). It covers the process (how the software is built and reviewed) as well as the product (what is tested and measured). This section explains the approach taken in IVVSP, the levels of testing used and the environment in which the tests ran.

### Quality Assurance Approach
Four practices were followed throughout the project:

- **Requirements traceability.** Every test case refers to a functional requirement (FR-nn) or a system requirement (SR-nn), so coverage of the specification can be checked.
- **Automated tests first.** Business rules, security controls and data validation are tested automatically with pytest; the suites run in under a minute and were run before every change was merged. GitHub also runs the API tests, builds the three websites and starts the whole server once for every pull request.
- **Measured quality.** Performance, accuracy and scalability were measured with repeatable scripts whose raw results are stored as JSON files in docs/report/results.
- **Review and regression.** Each defect found was fixed together with a new test, so it cannot silently return.

### Levels of Testing
Testing was carried out at the four levels usually distinguished in software engineering (Sommerville, 2016), as summarised in Table {tab+1}.

Table: Levels of testing used {w=18,47,35}
| Level | What was tested | How |
| Unit | Plate normalisation and voting, vehicle details, the plate recognisers, edge queue, TOTP, rate limiter, behaviour rules | pytest unit tests (vision and behaviour suites) |
| Integration | Each API endpoint with a real PostgreSQL database, including access control and the rule engine | pytest with the FastAPI test client against a test database |
| System | Complete user journeys in the dashboard and the citizen app, connected to the real API | Manual and scripted runs in Chrome; end-to-end video processing; a fresh installation with Docker |
| Acceptance | The system requirements SR-01 to SR-31 | Measurements and demonstrations, Section 5.9 |

### Test Environment
Table {tab+1} describes the two machines and the test data.

Table: Test environment {w=30,70}
| Item | Specification |
| Laptop | Intel Xeon W-10885M (8 cores, 2.4 GHz), 32 GB RAM, NVIDIA Quadro T2000 (4 GB), Windows 11; used during development |
| Server | Cloud machine with 4 processor cores (Intel Xeon, 2.3 GHz), 16 GB RAM, no graphics card, Linux; used for the final version |
| Software | Python 3.12 (laptop) and 3.13 (server), PostgreSQL, Node.js for the clients, Chrome for the web interfaces |
| Test tools | pytest, coverage.py, the project's load generator (scripts/bench_api.py), database benchmark (bench_db.py), backup benchmark (bench_backup.py) and the evaluation tools in services/vision/tools |
| Test data | An invented town with four gates, its staff, residents and 5,000 registry vehicles; recorded Lahore traffic video; the Vehicle-Rear set, video of two fixed roadside cameras in Brazil with labelled plates, makes and colours (de Oliveira et al., 2021); pictures of vehicles in Karachi (Ali, 2022); 46 photographs of Pakistani plates; 30 voice clips; generated tables of 10 million detections, 1 million reports and 500,000 cases |

## Test Case Specifications
Table {tab+1} specifies thirty-nine representative test cases, one or more for each group of requirements. Each is implemented as an automated test (named in the last column) and was run against the final code; all passed.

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
| TC-15 | FR-13 | Stolen plate waits for staff | Citizen reports a stolen plate with proof; staff confirm it | Entry is unconfirmed first, active after the confirmation | Pass (test_stolen_plate_report_waits_for_staff) |
| TC-16 | FR-14 | Owner notified of a sighting | Verified vehicle is detected by a camera | Owner receives a notification | Pass (test_register_own_vehicle_and_sighting_notification) |
| TC-17 | FR-15 | Voice complaint is stored and categorised | Upload an audio complaint | Transcript and suggested category saved | Pass (test_voice_complaint_stored) |
| TC-18 | FR-16 | Low-confidence plates do not alert | Ingest a watchlisted plate with confidence below the zone threshold | Detection stored, no alert | Pass (test_low_confidence_plate_does_not_trigger) |
| TC-19 | FR-18 | Re-ID similarity search | Ingest three detections with known signatures | Most similar sighting ranked first | Pass (test_reid_similarity_search) |
| TC-20 | FR-19 | Edge sync is idempotent | Send the same batch twice | Second batch reports all duplicates; no new rows | Pass (test_edge_sync_is_idempotent) |
| TC-21 | FR-20 | In by one gate, out by another | A plate enters at Gate 1 and leaves at Gate 3 | One visit with both times | Pass (test_in_by_one_gate_out_by_another_is_one_visit) |
| TC-22 | FR-20 | Late readings from an offline gate | The entry is delivered after the exit | The two are joined into one visit | Pass (test_late_readings_from_an_offline_gate_complete_the_visit) |
| TC-23 | FR-21 | Visitor pass | Visitor with a pass arrives and stays too long | Resident notified on arrival; overstay alert | Pass (test_resident_pass_notifies_host_and_overstay_alerts) |
| TC-24 | FR-22 | Permissions can be edited | Super admin takes a permission away from a role | The next request of that role is refused | Pass (test_permissions_can_be_edited_and_are_enforced) |
| TC-25 | FR-23 | Webhook is signed and scoped | An alert is raised in one society | Signed message only to the webhooks that cover it | Pass (test_webhook_is_signed_and_scoped) |
| TC-26 | FR-04 | Automatic escalation | One alert older than 30 minutes, one newer | Only the older one is escalated; senior staff told | Pass (test_only_late_unacknowledged_alerts_escalate) |
| TC-27 | FR-04 | Plate on the wrong vehicle | The camera sees another make than the record | Mismatch alert that names the difference | Pass (test_mismatch_alert) |
| TC-28 | FR-02 | Correct a misread plate | Operator corrects the plate of a false alert | Alert closed, gate log moved, rules run again | Pass (test_correction_moves_alerts_and_gate_log) |
| TC-29 | FR-17 | Search by description | "red Mehran" with a time and a place | Matching vehicles first, near matches marked | Pass (test_search in test_describe.py) |
| TC-30 | FR-07 | Closed case is archived | The clean-up runs after the retention period | Archive file with case and files; no more changes | Pass (test_case_moves_to_the_archive) |
| TC-31 | FR-24 | Accident reaches the zone | A camera sends an accident with two vehicles; one drives off | Alarm for the staff of this zone only; pictures; one vehicle marked as gone | Pass (test_accident_reaches_the_zone_with_vehicles_and_pictures) |
| TC-32 | FR-25 | Same car, other plate | A car is near two incidents with different plates | It comes first, with the earlier incident as the reason | Pass (test_same_car_with_another_plate_near_two_incidents) |
| TC-33 | FR-25 | Residents are not suspects | A vehicle that is in the street on most days | Marked "often here" and not put first | Pass (test_someone_who_is_always_here_is_not_suspicious) |
| TC-34 | FR-26 | Locked vehicle moves | A camera reads the plate of a locked vehicle | The owner is asked; the answer closes or raises the alert | Pass (test_locked_vehicle_asks_the_owner_who_answers) |
| TC-35 | FR-26 | One-tap theft report | A verified owner reports the vehicle stolen, later has it back | On the watchlist at once, and off again | Pass (test_stolen_goes_on_the_watchlist_at_once_and_found_takes_it_off) |
| TC-36 | FR-27 | Nobody answers a call for help | A call waits for more than 2 minutes | Senior staff are told; the caller is asked to ring 15 | Pass (test_nobody_answers) |
| TC-37 | FR-15 | Deadline of a complaint passes | A complaint is not answered in time | Senior staff and the citizen are told | Pass (test_late_answer_is_told_to_senior_staff_and_the_citizen) |
| TC-38 | FR-15 | The answer did not help | The citizen sends a resolved complaint back, twice | Opened again with a new deadline; the second time is refused | Pass (test_not_solved_opens_it_again_once) |
| TC-39 | FR-28 | Security report | A town with a broken camera, visits and late answers | Each check shows the right result and figures | Pass (test_report in test_readiness.py) |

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
Use case testing runs each use case's main flow and then its alternative and exception flows. Table {tab+1} shows this for five of the most important use cases; the other use cases were covered in the same way by the automated suites and by the system tests in Section 5.7.

Table: Use case test results {w=12,22,48,18}
| Use case | Flow | Scenario and observed behaviour | Result |
| UC-01 | Main | Citizen registers with consent, receives a code, enters it and lands on the home screen | Pass |
| UC-01 | Exception | Wrong code: "attempts remaining" shown; expired code: asked to request a new one | Pass |
| UC-05 | Main | Admin opens a case, assigns an officer, officer works and submits it, admin closes it | Pass |
| UC-05 | Alternative | Admin returns the case to in progress with comments; later re-opens a closed case | Pass |
| UC-05 | Exception | Officer tries to close a case: refused; closing without notes: refused | Pass |
| UC-12 | Main | Citizen reports a suspicious vehicle with photos and location; reference number shown | Pass |
| UC-12 | Exception | Report without location refused; a sixth photo is refused | Pass |
| UC-13 | Main | Citizen reports a stolen plate with proof; the plate waits as unconfirmed; staff confirm it and it becomes active | Pass |
| UC-13 | Alternative | Admin rejects the report after review; the watchlist entry is removed | Pass |
| UC-20 | Main | A car enters at one gate and leaves at another; the gate log shows one finished visit | Pass |
| UC-20 | Alternative | The plate was not read; the guard adds the passage by hand | Pass |

## White Box Testing
White-box testing uses knowledge of the code to choose tests that exercise its internal structure. Three measures were used: cyclomatic complexity to decide how many independent paths need testing, coverage measured by coverage.py while the automated suites ran, and basis path testing of a security-critical function.

### Cyclomatic Complexity
Cyclomatic complexity measures the number of linearly independent paths through a piece of code (McCabe, 1976). For a control flow graph with E edges, N nodes and P connected components it is:

$$ V(G) = E − N + 2P

For a single function it also equals the number of decisions plus one. Table {tab+1} lists the most complex functions in the back end, computed from the code with a small script that counts decision points (if, for, while, except, boolean operators and conditional expressions).

Table: Cyclomatic complexity of the most complex API functions {w=34,26,16,24}
| Function | Module | V(G) | Main reason |
| staff_may_open | logic.py | 29 | Which stored files a person may open: detections, alerts, gates, cases, reports |
| fits | incidents.py | 25 | How well a vehicle fits the words of a witness |
| _plate_reasons | incidents.py | 24 | Reasons to check a vehicle: watchlist, mismatch, gate, pass, driving |
| run_detection_rules | logic.py | 19 | Watchlist, clone, speed, mismatch, moved vehicle, owner notification |
| _place | routers/users.py | 19 | Society, zones and gates of a staff account |
| act_on_alert | routers/alerts.py | 19 | Six actions, each with its own rules |
| moved_rule | protection.py | 18 | Locked, parked in view, answered, at an exit gate |
| vehicle_differences | logic.py | 17 | Type, make and colour against the record |
| update_user | routers/users.py | 17 | Which fields may change, and by whom |
| search | describe.py | 17 | Search by description with near matches |
| create_report | routers/citizen.py | 16 | Report type rules, files, location |
| change_status | routers/cases.py | 16 | Transition, role, notes, closing side effects |

A common guideline asks for a review of functions above about ten. The highest value belongs to the function that decides whether a member of staff may open a stored picture or document. It is a long list of separate permissions rather than nested logic, and because a mistake there would leak personal data, it is tested from both sides: people who may open a file and people who may not. Each of the other functions also has tests of its own.

### Statement Coverage
Statement coverage is the share of executable statements run at least once by the tests. It was measured with coverage.py while the complete API suite ran against PostgreSQL. Table {tab+1} gives the figures by module.

Table: Statement and branch coverage of the API {w=34,16,16,17,17}
<<COVTABLE>>

Overall, the API suite executes <<STMT>>% of statements, well above the 70% required by SR-25. The least covered modules are the mailer (which talks to a real SMTP server, replaced by a stub in tests) and the review and alerts routers, whose remaining paths are mostly error messages. The vision unit tests cover 62% of the statements of the vision service: the vehicle reader (98%), the behaviour rules (100%), the pipeline (77%) and the plate recogniser (81%). The programs that connect to cameras and to the network are exercised instead by the video runs in Section 5.5.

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
The final pipeline was timed on 300 frames of 1080p video from a fixed camera (Vehicle-Rear, camera 1) on the server, which has four processor cores and no graphics card. Table {tab+1} breaks the time down by stage.

Table: Vision pipeline timing of the final version on 1080p video, four processor cores, no graphics card {w=52,16,16,16}
| Stage | Mean (ms) | Median (ms) | 95th pct (ms) |
| Full pipeline per frame | 161.3 | 122.9 | 365.1 |
| Vehicle detection and tracking (YOLO11m + ByteTrack) | 115.0 | 114.5 | 121.8 |
| Plate detection on the full frame (1280 pixels) | 62.8 | 62.6 | 66.4 |
| Plate detection per vehicle crop | 32.2 | 29.4 | 56.7 |
| EasyOCR per plate, asked only when the other readers differ | 139.6 | 140.0 | 180.0 |
| Colour, make, body and signature per vehicle | 105.2 | 104.8 | 109.1 |

The mean of 161 ms per frame, or 6.2 frames per second, meets the target of SR-07 (at most 200 ms per frame) even without a graphics card. Single frames in which several vehicles need reading take longer, up to 365 ms at the 95th percentile. At a gate, where vehicles slow down, six frames per second are enough; the accuracy in Section 5.5.3 was measured at five.

An earlier version was timed during development on the laptop with its 4 GB graphics card: 44.7 ms per frame, or 22.4 frames per second, with 247 MB of graphics memory. That version had two plate readers and a simpler colour method. The final version has not been timed again on that card.

### Plate Reading Accuracy on Photographs
Plate reading was the weakest part of the first prototype, so it was measured carefully. Forty-six photographs of Pakistani plates were read by four configurations. Table {tab+1} and Figure {fig+1} show the results.

Table: Plate reading accuracy on 46 photographs {w=36,18,20,14}
| Reader | Exact plates | Characters correct | Unreadable |
| EasyOCR only (first version) | 21 (45.7%) | 68.1% | 12 |
| Trained recogniser only | 28 (60.9%) | 71.6% | – |
| Two readers that check each other (second version) | 44 (95.7%) | 99.1% | 0 |
| Three readers with a vote (final version) | 43 (93.5%) | 96.9% | 1 |

![Plate reading accuracy on photographs](../../diagrams/results/plates_before_after.png){w=140}

The third reader costs one photograph here. It was kept because these photographs are clear and close, while a gate camera sees small, tilted and moving plates, and there it makes a very large difference, as the next section shows. Two limits of this test should be stated: the labels were typed from the pictures and are being checked a second time by hand, and two of the 46 plates also occur in other pictures of the training data.

### Plate Reading Accuracy in Live Video
No labelled video of a Pakistani gate exists, so the live test uses the Vehicle-Rear set: two fixed cameras close to the road, with the plate of every vehicle labelled. The plates are Brazilian, with three letters and four digits like most Pakistani ones. The complete pipeline ran on 150 seconds of each camera at five frames per second. This part of the video was not used while the pipeline was being tuned. Table {tab+1} and Figure {fig+1} show how many vehicles got exactly the right plate.

Table: Plates of passing vehicles read exactly by the live pipeline {w=46,18,18,18}
| Version | Camera 1 | Camera 2 | Both |
| Second version (two readers) | 10 of 41 | 7 of 24 | 17 of 65 (26.2%) |
| Third reader, better tracking and timing of the reads | 37 of 41 | 19 of 24 | 56 of 65 (86.2%) |
| Final version | 37 of 41 | 22 of 24 | 59 of 65 (90.8%) |

![Plates read in live video](../../diagrams/results/plates_live.png){w=140}

A vehicle counts as right only if exactly its plate was sent within five seconds of its passing. The pipeline also sent 24 plates that match no labelled vehicle: some are vehicles that the data set does not label and some are misreadings, and the labels do not allow the two to be separated. Cars reached 58 of 61. Motorcycles were weak in this version, one of four, because their plates are small and have two lines. On the two Lahore junction recordings most vehicles are too far from the camera for their plates to be legible, which is the situation that vehicle details and matching are designed to cover. A camera must therefore be placed to see plates closely.

The fourth reader, for two-line plates, was tested on 45 single pictures of motorcycles from the same videos, which it had not seen in training. With it the vote read 25 of the 45 correctly instead of 18. Of the answers with a confidence of at least 0.6, 21 were right and 2 were wrong, compared with 16 and 3 before. The low-confidence answers were wrong more often than before (7 instead of 2), which does little harm, because a reading below the zone's limit raises no alert. The cuts and rotations were chosen on the same pictures, so the gain elsewhere may be a little smaller. The results for cars did not change.

The number of pictures a second matters even more for motorcycles, because their small plates are close enough to read for less than half a second. In stretches of both videos with 15 motorcycles, 5 plates were read when the camera program looked at 5 pictures a second, and 12 when it looked at 10. A processor without a graphics card manages about 6, so cameras on roads with many motorcycles need a computer with one.

### Vehicle Details and Matching
Table {tab+1} shows the results for colour, body type, make and model, and for finding the same vehicle at the other camera by its look alone. The Karachi pictures used for testing were not used for training, but they come from the same collection.

Table: Accuracy of vehicle details and matching {w=34,22,44}
| Detail | Test set | Result |
| Colour | 602 vehicles, Vehicle-Rear | 512 right (85.0%); when sure, 349 of 374 (93.3%) |
| Make and model, 33 known models | 751 pictures, Karachi | 723 right (96.3%); when sure, 597 of 601 (99.3%) |
| Vehicles of other models | 578 vehicles, Vehicle-Rear | 42 (7.3%) were given the name of a known model; the others stayed unknown |
| Body type | 751 pictures, Karachi; 413 vehicles, Vehicle-Rear | 729 right (97.1%); 310 right (75.1%) |
| Same vehicle at the other camera | 108 searches among 133 vehicles | Right vehicle first in 105 (97.2%), in the first five in all 108 |

The colour labels come from registration papers and some are visibly wrong, so the true figure is probably a little higher. Body type is weaker on the second set, which shows vehicles from behind. The threshold for similar vehicles (0.5) keeps 90.7% of the pairs that show the same vehicle and 0.5% of the pairs that show different ones.

### Behaviour Rules
The rules were tested on 150 seconds of ordinary traffic from each of the two cameras. With the lane drawn in the true direction, wrong-way driving and stopping raised no false alarm among 109 vehicles. Nobody drives the wrong way in this video, so the lane was then drawn in the opposite direction, which makes every vehicle a wrong-way driver: 76 of 109 (69.7%) were caught. Hard braking raised three false alarms and is therefore switched off. The first rule for collisions, which compared the boxes of two vehicles, was replaced by the network described below.

### Accident Detection
The network was measured once, after all choices had been made, on the 346 clips of the ACCIDENT benchmark (Picek et al., 2026) that were kept apart. They show real crashes seen by street cameras, by day and at night. A crash counts as found if the alarm names its place and a moment within four seconds of the labelled one. Table {tab+1} gives the results.

Table: Crashes found in 346 unseen clips from street cameras {w=60,20,20}
| Clips | Found | Share |
| All | 186 of 346 | 53.8% |
| By day | 134 of 241 | 55.6% |
| At night | 52 of 105 | 49.5% |
| Head-on | 13 of 16 | 81.3% |
| From the side (T-bone) | 57 of 99 | 57.6% |
| One vehicle alone | 74 of 136 | 54.4% |
| Sideswipe | 21 of 45 | 46.7% |
| Rear-end | 21 of 50 | 42.0% |

The alarm came 3.0 seconds after the crash (median). In the 925 seconds of video before the crashes there were 21 false alarms. This part is short and always just before a crash, so ordinary traffic was measured separately, on cameras that the network had never seen. In 21 minutes from a road camera in Brazil and at Liberty Chowk in Lahore, by day and in dry weather, there was no false alarm. In 29 minutes from two junctions in Denmark, recorded in rain and snow, there were 12, which is too many for a control room.

When staff press No, false alarm, the camera becomes stricter near that spot. This rule was tried by replaying the recordings from Denmark in order. The replay takes its pictures at slightly different moments and gives 9 false alarms without the rule, 7 of them from one spot far from the camera; with the rule 6 remain. The rule helps but does not solve the problem. Cameras should therefore look at the road from close by, and rain and snow need more training material.

These figures mean that the alarm is an aid and not a replacement for people: it misses almost half of the crashes, so residents' reports and SOS calls stay just as important, and a member of staff confirms each alarm before anyone is sent. No crash video from Pakistan with labels was available, so the accuracy on roads in Lahore is not known. The network needs 0.27 seconds of work for each second of video on a four-core processor. It looks at six pictures a second. A slow computer that runs all models manages fewer, so the camera program passes the skipped pictures on to it in a small size. On 48 tuning clips this gave the same result at four pictures a second as at full speed (22 and 21 found); without it, 19 were found.

### Voice Complaint Transcription
On the laptop, thirty English complaints were transcribed by faster-whisper (small model, CPU, 8-bit). The word accuracy was 92.7% (word error rate 7.3%), the category suggested from the transcript matched the intended category in 26 of 30 clips (86.7%), and each clip took 4.45 seconds on average. This meets SR-20 (at least 85% word accuracy). The clips were synthesised English speech; a set of thirty Urdu sentences and the tool to score them are ready in the repository, but recordings by speakers are still needed, so the accuracy for Urdu is not known.

### Response Times of the Interfaces
On the laptop, the dashboard's sign-in page, served by the development server with an empty browser cache, showed its first content after a median of 968 ms over five loads (SR-08: at most 3 s). A citizen's plate check through the API took a median of 8.3 ms and at most 17.7 ms over 90 requests (SR-10: at most 5 s).

### API Under Normal Load
The load generator simulated users who call a realistic mix of dashboard and app endpoints and pause for two seconds between calls. The API, PostgreSQL and the generator ran on the same machine, which makes the figures conservative. Table {tab+1} and Figure {fig+1} show the results.

Table: API under normal load (2 s think time) {w=24,12,16,12,12,12,12}
| Machine, API processes | Users | Requests per s | Median (ms) | 95th pct (ms) | 99th pct (ms) | Errors |
| Server, 4 (final version) | 100 | 44.1 | 8.8 | 17.9 | 26.2 | 0% |
| Server, 4 (final version) | 500 | 216.2 | 15.0 | 40.8 | 58.8 | 0% |
| Laptop, 4 | 100 | 41.9 | 14.5 | 28.7 | 40.9 | 0% |
| Laptop, 4 | 500 | 205.1 | 29.5 | 69.4 | 97.6 | 0% |
| Laptop, 1 | 100 | 42.1 | 16.9 | 45.8 | 72.5 | 0% |
| Laptop, 1 | 500 | 143.6 | 911.1 | 1181.1 | 2114.8 | 0% |

![API response time under load with one and four worker processes](../../diagrams/results/api_load.png){w=140}

The final version served 500 concurrent users at 216 requests per second with a 95th-percentile response of 41 ms and no errors, meeting SR-09. A single process could not keep up at 500 users, which confirms that the design scales out by adding processes (SR-22).

### Database at Scale
SR-23 asks for answers within 500 ms on ten million detections. The main queries were first timed on the laptop before and after the indexing work. The final version was then timed on the server with 10,000,000 detections, 1,000,000 citizen reports and 500,000 cases (3,915 MB for the detections and their indexes). Table {tab+1} and Figure {fig+1} show the medians of five runs.

Table: Query times on 10 million detections {w=43,19,19,19}
| Query | Laptop, before indexing (ms) | Laptop, after indexing (ms) | Final version, server (ms) |
| Exact plate search | 48,394 | 50.6 | 16.7 |
| Partial plate search (5 characters) | 1,838 | 103.0 | 21.2 |
| Newest 25 detections (dashboard default) | 291.6 | 32.8 | 12.9 |
| Vehicle type and colour filter | 1,384 | 129.3 | 73.7 |
| Zone, last 24 hours | 16.5 | 50.3 | 10.5 |
| Vehicle travel path, 30 days | 12.7 | 16.6 | 10.0 |
| Overview statistics | 108.8 | 89.6 | 171.3 |
| Detections time series, 24 h | 51.3 | 54.3 | 28.8 |
| Hotspots | 8.8 | 7.3 | 4.9 |
| Breakdown by vehicle type, 7 days | 880.2 | 791.2 | 345.2 |
| Ingest one detection with rules | 11.3 | 9.8 | 9.0 |
| Citizen reports, newest 25 | – | – | 43.7 |
| Cases, search by part of the number | – | – | 274.7 |

![Query times on 10 million detections](../../diagrams/results/db_scale.png){w=145}

All nineteen operations timed on the final version stay below 500 ms; the slowest single run took 348 ms. The exact plate search, the most frequent investigative query, became almost a thousand times faster through indexing. The seven-day breakdown is the slowest statistic, because it must count every detection in the week. It took 0.8 s on the laptop and 0.35 s on the server with the same query, so the target depends on the machine for this one page.

### Three Days Without a Network
NFR-11 asks a gate to work for 72 hours without a connection. The queue of an edge agent was filled with 6,000 detections with real pictures, spread over 72 hours, which took 0.71 GB of disk. While the agent was sending them, it was killed twice and started again. All 6,000 detections arrived exactly once, in 1.1 minutes, and the queue was empty afterwards. A shorter test with the running pipeline is described as ST-10.

### Backup and Recovery
On the laptop, a full backup of the 10-million-row database produced a 648 MB file in 65 seconds, and a restore with four parallel jobs took 130 seconds; the row counts of every table matched afterwards. Recovery therefore takes minutes, far within the four-hour target of SR-18.

## Stress Testing
Stress testing pushes the system beyond its expected load to find its breaking point and to see how it fails. This test was made on the laptop during development. The same endpoints were called with no pause between requests, so every simulated user keeps the server permanently busy. Table {tab+1} shows the results.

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
| ST-13 | A resident makes a visitor pass in the app; the guard sees it; the visitor enters at one gate and leaves at another | App, gates, dashboard | Pass |
| ST-14 | An operator finds a vehicle by a description, opens a sighting and corrects its plate | Vision, search, alerts | Pass |
| ST-15 | A case is opened from a citizen's report, worked and closed; each step appears on the citizen's timeline | Dashboard, cases, app | Pass |
| ST-16 | The clean-up archives a closed case; the archive file is downloaded and holds the case and its pictures | Governance, cases | Pass |
| ST-17 | The platform is installed on an empty machine with Docker; the check script reaches all four addresses over HTTPS | Deployment | Pass |
| ST-18 | The citizen app and website are walked through in Urdu, right to left, at phone and desktop widths in a browser | App, website | Pass |
| ST-19 | Staff search around a robbery; the car with a false plate comes first and is added to a new case | Incidents, map, cases | Pass |
| ST-20 | An owner locks a car; a camera sees it; the owner reports it stolen in the app; the next camera raises an alert | App, rules, watchlist | Pass |
| ST-21 | A citizen calls for help; the red bar appears in the control room, an admin takes the call and the caller sees it; a possible accident at the same time raises its own alarm | App, WebSocket, dashboard | Pass |
| ST-22 | A citizen sends an answered complaint back; a complaint shows staff what the cameras near it saw; the security report is downloaded as a PDF | App, reports, readiness | Pass |

In ST-20 and ST-21 the sightings and the accident were sent to the server by a small script, in the same form in which the camera program sends them. System testing also found real defects, all of which were fixed before this report: photo uploads from the web version of the app arrived empty, adding a vehicle failed when make and model were left blank, a pending vehicle's sightings appeared as an error instead of a status, the System Health card showed a meaningless "updated" time before its first reading, a dropdown field nested one button inside another on the web build, three retention settings had no effect, and a help text on the dashboard could block a click.

## Regression Testing
Regression testing re-runs existing tests after every change, to make sure that a fix in one place has not broken something elsewhere. All automated suites were run after every change and again for this report. Table {tab+1} shows the final run.

Table: Final regression run of all automated suites {w=34,36,10,10,10}
| Suite | Scope | Tests | Failed | Time (s) |
<<REGROWS>>

All <<TOTAL>> tests pass. The behaviour suite tests the Model 2 rules and their geometry, which feed the behaviour alerts.

## Results Against the System Requirements
Table {tab+1} brings the results together and checks each system requirement from Chapter 2. "Met" means it was measured or demonstrated; "Deployment" means it depends on a real installation over time and could not be measured in this project; "Open" means the test needs people or devices and has not been done yet.

Table: Verification of the system requirements {w=9,45,30,16}
| ID | Requirement (short) | Evidence | Status |
| SR-07 | Vision ≤ 200 ms per 1080p frame | 161 ms mean without a graphics card (Section 5.5.1) | Met |
| SR-08 | Dashboard first view ≤ 3 s | 0.97 s first paint | Met |
| SR-09 | 500 users, 95th pct ≤ 500 ms | 40.8 ms, 0% errors | Met |
| SR-10 | Plate status ≤ 5 s | 8.3 ms median | Met |
| SR-11 | TLS 1.2+ | HTTPS on all four addresses of the installed platform (ST-17) | Met |
| SR-12 | bcrypt cost ≥ 12 | test_bcrypt_cost_default_is_12 | Met |
| SR-13 | No cross-role or cross-zone access | Zone isolation and role tests | Met |
| SR-14 | Token lifetimes, revocation, two-factor | Token and two-factor tests | Met |
| SR-15 | Rate limit 100 per minute, HTTP 429 | test_rate_limit_middleware_returns_429 | Met |
| SR-16 | 99.5% uptime | Requires a production host | Deployment |
| SR-17 | No loss or duplicates after outage | 72 h test, edge queue and sync tests, ST-10 | Met |
| SR-18 | Daily backup; restore ≤ 4 h | Nightly backup job; restore 130 s | Met |
| SR-19 | New citizen reports within 5 min | Not yet timed with new users | Open |
| SR-20 | Speech ≥ 85% word accuracy | 92.7% on English clips; Urdu not yet measured | Met for English |
| SR-21 | Searchable in-app help | Help & Guide, and help texts on every page | Met |
| SR-22 | Scale out without design changes | 1 to 4 processes, Section 5.5.8 | Met |
| SR-23 | Queries ≤ 500 ms at 10 M rows | All 19 operations on the server, slowest 348 ms | Met |
| SR-24 | New zone from the UI | Zones & Devices screen | Met |
| SR-25 | ≥ 70% statement coverage | <<STMT>>% (API) | Met |
| SR-26 | OpenAPI documentation of every endpoint | test_openapi_documents_all_routes | Met |
| SR-27 | Health metrics every 30 s | System Health card, test_stats_and_health | Met |
| SR-28 | Android, iOS and web | Web version tested at phone and desktop sizes; phones not yet tested | Partly met |
| SR-29 | Scripted installation | Docker Compose with setup.py and check.py (ST-17) | Met |
| SR-30 | AES-256 for personal data | test_pii_encrypted_at_rest | Met |
| SR-31 | Scheduled deletion | Retention tests, TC-10, TC-30, ST-16 | Met |

## Chapter Summary
IVVSP was tested at unit, integration, system and acceptance level. Thirty-nine specified test cases, 50 black-box design cases and twenty-two system scenarios passed, and the final regression run of <<TOTAL>> automated tests had no failures. The API reached <<STMT>>% statement and <<BRANCH>>% branch coverage. The final version reads 43 of 46 photographed plates and 59 of 65 plates of passing vehicles, processes 6.2 frames per second without a graphics card, answers 500 users within 41 ms and queries ten million detections within 350 ms. Stress testing located the breaking point in the database connections. Of the 25 non-functional requirements, 21 were met, Urdu speech and the citizen app on phones were met only in part, the five-minute test with new citizens is still open, and availability can only be shown by a real installation.
