# Summary and Conclusion
> This chapter looks back at the project as a whole. It summarises what was built, checks each objective from Chapter 1 against the evidence from testing, states the contributions and limitations of the work, and draws conclusions.

## Project Summary
IVVSP began from a practical problem: cameras in Pakistani cities record enormous amounts of traffic, but the systems behind them depend almost entirely on reading a plate, stop working when the network fails, and leave citizens with no part in the process. The project set out to build a platform that identifies vehicles even when their plates cannot be read, that turns detections into alerts and investigations, and that lets citizens contribute safely.

The finished system has five parts that work together. The vision service detects and tracks vehicles in live video, reads Pakistani plates with a trained ensemble, and records each vehicle's type, colour and appearance signature. An edge agent does the same at cameras with unreliable links, storing detections locally until they can be sent. The FastAPI back end applies the detection rules, manages alerts, cases, watchlists and citizen reports, and protects data with role-based access, two-factor sign-in, encryption and a tamper-evident audit log. The React dashboard gives super admins, zone admins and field officers live monitoring, tracking and case management. The Expo mobile app lets citizens check plates, report vehicles and incidents by text, photo or voice, and monitor their own vehicles.

## Achievement of the Objectives
Table {tab+1} compares each objective with the evidence gathered in Chapter 5.

Table: Achievement of the project objectives {w=26,52,22}
| Objective | Evidence | Status |
| 1. Multi-signal identification | Plates read exactly in 95.7% of test photographs (45.7% before); type, colour and 512-value appearance signatures recorded for every vehicle; similar-sighting search tested (TC-19) | Achieved |
| 2. Real-time dashboard | Detections are pushed to open dashboards by WebSocket as soon as they are stored (TC-05); dashboard shows first content in under 1 s; all modules role-filtered | Achieved |
| 3. Citizen mobile app | Registration, plate check, three report types, vehicle monitoring and tracking tested end to end (ST-04 to ST-09) | Achieved |
| 4. Suspicious activity and clone detection | Watchlist, clone, anomaly and citizen-report alerts tested (TC-12, TC-18, clone tests) | Achieved |
| 5. Case management | Full life cycle, all 16 state transitions and the closing decision table pass; evidence fingerprinted; summary PDF | Achieved |
| 6. Offline and edge operation | 60-second outage: 49 queued detections uploaded, 0 lost, 0 duplicates (ST-10) | Achieved |
| 7. Secure and scalable architecture | 500 users at 69 ms (95th percentile); 10 of 11 queries under 500 ms at 10 million detections; 88% statement coverage; security tests pass | Largely achieved |
| 8. Voice complaints | 92.7% word accuracy, 86.7% correct category on 30 English clips | Achieved for English |

Two objectives are marked with a qualification. Objective 7 is largely achieved because one statistics query takes 0.8 s at ten million rows and stress testing showed that the database connection pool limits throughput under extreme load; both have clear remedies (Chapter 9). Objective 8 was evaluated only on English speech; the speech model supports Urdu, but it was not measured with Urdu recordings.

## Contributions
The project makes four contributions that go beyond assembling existing components:

- **An ensemble plate reader for Pakistani plates.** A compact recogniser trained on locally collected plates, combined with a general reader under the Pakistani plate format, more than doubled exact-plate accuracy on the test set.
- **Identification without a plate.** Every sighting carries type, colour and an appearance signature, so a vehicle with a hidden or cloned plate can still be followed across cameras.
- **Citizen reports joined to surveillance.** A citizen's report is automatically compared with recent camera sightings of the same plate, and a stolen-plate report puts the plate on the watchlist immediately.
- **An auditable chain from detection to case.** Each alert can be followed through a case with evidence, notes and approval, every step recorded in a hash-chained log.

## Limitations
The work also has limitations that should be stated plainly:

- The vehicle registry is simulated because there was no access to the national registration database; the interface is designed so that a real registry can replace it.
- Plate reading was evaluated on 46 photographs and a small number of videos. Plates far from the camera, at night or in heavy rain were not measured systematically.
- The system was tested on one laptop with recorded video. Availability, TLS configuration and response times for real users at real sites could only be specified, not measured.
- Speech recognition was evaluated on synthesised English speech only.
- The behaviour model (wrong-way driving, stopping, hard braking) was tested on its rules with constructed tracks, not validated against labelled real incidents.

## Conclusion
The project shows that an affordable, self-hosted platform can bring together real-time vehicle surveillance, multi-signal identification, investigation management and citizen participation, and that it can do so on a single laptop with a 4 GB GPU. The measured results (22.4 frames per second, 95.7% exact plate reading, sub-second queries over ten million detections and 500 simultaneous users) show that the design is practical, and the extensive automated testing gives confidence that its rules and security controls behave as specified. Most importantly, the system keeps working when the plate cannot be read or the network goes down, which are exactly the situations in which existing systems fail. With access to a real registry and a pilot at a few junctions, IVVSP could move from a final-year project to a useful tool for traffic and police departments.
