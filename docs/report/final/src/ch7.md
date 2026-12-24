# Summary and Conclusion
> This chapter looks back at the project as a whole. It summarises what was built, checks each objective from Chapter 1 against the evidence from testing, states the contributions and limitations of the work, and draws conclusions.

## Project Summary
IVVSP began from a practical problem: cameras in Pakistani cities record enormous amounts of traffic, but the systems behind them depend almost entirely on reading a plate, stop working when the network fails, and leave citizens with no part in the process. The project set out to build a platform that identifies vehicles even when their plates cannot be read, that turns detections into alerts and investigations, and that lets citizens contribute safely. In its final phase it was also made ready for gated towns, first at their gates and then on all their roads.

The finished system has six parts that work together. The vision service detects and tracks vehicles in live video, reads plates by a vote of several readers, records each vehicle's type, colour, make and appearance signature, and watches the road for accidents and dangerous driving. An edge agent does the same at cameras with unreliable links, storing detections locally until they can be sent. The FastAPI back end applies the detection rules, joins gate passages into visits, manages alerts, cases, watchlists, visitor passes and citizen reports, and protects data with role-based access, two-factor sign-in, encryption and a tamper-evident audit log. For the time after an incident, it lists the vehicles that were near, answers calls for help, asks owners about locked vehicles that move, and reports on the state of the security. The React dashboard gives seven staff roles, from super admin to gate guard, the pages they need. The citizen app and website let citizens check plates, report vehicles and incidents by text, photo or voice, make visitor passes and monitor their own vehicles, in English or Urdu. A public site presents the platform, and everything installs on one server.

## Achievement of the Objectives
Table {tab+1} compares each objective with the evidence gathered in Chapter 5.

Table: Achievement of the project objectives {w=26,52,22}
| Objective | Evidence | Status |
| 1. Multi-signal identification | Plates of 59 of 65 vehicles in live video and 93.5% of photographs read exactly; colour right for 85%, known models for 96%; the same vehicle found first at the second camera in 105 of 108 searches | Achieved |
| 2. Real-time dashboard | Detections are pushed to open dashboards by WebSocket as soon as they are stored (TC-05); dashboard shows first content in under 1 s; all modules role-filtered | Achieved |
| 3. Citizen mobile app | Registration, plate check, three report types, vehicle monitoring and tracking tested end to end (ST-04 to ST-09) | Achieved |
| 4. Suspicious activity and clone detection | Watchlist, clone, mismatch, speed, gate, lane and citizen-report alerts tested (TC-12, TC-18, TC-26, TC-27); no false alarm of the lane rules among 109 vehicles | Achieved |
| 5. Case management | Full life cycle, all 16 state transitions and the closing decision table pass; evidence fingerprinted; summary PDF | Achieved |
| 6. Offline and edge operation | 72 hours of events kept and sent with 0 lost and 0 duplicates, although the agent was killed twice (Section 5.5) | Achieved |
| 7. Secure and scalable architecture | 500 users at 41 ms (95th percentile); all 19 operations under 500 ms at 10 million detections; <<STMT>>% statement coverage; security tests pass | Achieved |
| 8. Voice complaints | 92.7% word accuracy, 86.7% correct category on 30 English clips | Achieved for English |
| Added goal: gated towns | Visits across several gates, residents, passes, seven roles, public site and one-server installation tested (TC-21 to TC-25, ST-13, ST-17) | Achieved |
| Added goal: problems inside the towns | Accident response, incident search, parked lock, calls for help, deadlines and security report tested (TC-31 to TC-39, ST-19 to ST-22) | Achieved in tests; not yet used by a real town |

One objective carries a qualification: voice complaints were evaluated only on English speech. The speech model supports Urdu and the test sentences are ready, but it has not been measured with Urdu recordings.

## Contributions
The project makes six contributions that go beyond assembling existing components:

- **A voting plate reader for Pakistani plates.** A compact recogniser trained on local plates votes with two general readers under the Pakistani plate format. Exact plates rose from 21 to 43 of 46 on photographs, and from 17 to 59 of 65 vehicles in live video.
- **Identification without a plate.** Every sighting carries type, colour, make and an appearance signature, so a vehicle with a hidden or cloned plate can still be found by its look or by a description in words.
- **One record for many gates.** Passages at all gates of a society form visits, even when a gate was offline and reports late, and unusual visits raise alerts.
- **From a place and a time to a vehicle.** After an incident, staff see the vehicles that were near and why some should be checked first. A car that returns with another plate is connected with the earlier incident by its look.
- **Citizen reports joined to surveillance.** A citizen's report is automatically compared with recent camera sightings of the same plate, a stolen-plate report becomes an active watch as soon as staff confirm it, and the citizen can follow each step.
- **An auditable chain from detection to case.** Each alert can be followed through a case with evidence, notes and approval, every step recorded in a hash-chained log.

## Limitations
The work also has limitations that should be stated plainly:

- The vehicle registry holds invented demonstration data. The interface is designed so that a real registry can replace it.
- Plate reading was evaluated on 46 photographs of Pakistani plates and on labelled video from Brazil, because no labelled video of a Pakistani gate exists. Plates at night, in heavy rain and in dense, slow traffic were not measured, and motorcycle plates are read well only when at least 10 pictures a second are processed (12 of 15, against 5 of 15 at 5 pictures a second).
- The search around an incident, the parked lock, calls for help and the security report were tested with invented incidents and vehicles. How often two similar cars are taken for one in a real town is not known, so the system offers leads and staff decide. The parked lock sees a theft only when the vehicle passes a camera that can read its plate, which is harder for motorcycles.
- A call for help reaches the staff of the town, not the police. A direct link to 15 or 1122 needs an agreement with these services.
- Colour and make were trained and tested on two collections of pictures. The make and model are known for 33 models only.
- The system was tested on two machines with recorded video, not at a real gate. Availability over weeks and the work of real guards and residents could not be measured.
- The citizen app was tested in browsers at phone and desktop sizes. Push messages and the camera scanner still have to be tried on real phones, and the Urdu texts have to be read by more native speakers.
- The accident alarm found 54% of 346 unseen crashes and raises false alarms, above all in rain and snow. It was not measured on crashes in Pakistan, and its training videos may be used only for non-commercial purposes.
- Speech recognition was evaluated on synthesised English speech only.
- The lane rules were tested on ordinary traffic and on lanes drawn in reverse, not on recorded real incidents. The rule for hard braking is switched off.
- Stress testing showed that database connections limit throughput when 500 users send requests without any pause. A connection pooler would be the remedy for a much larger installation.

## Conclusion
The project shows that an affordable, self-hosted platform can bring together real-time vehicle surveillance, multi-signal identification, gate control, help after incidents, investigation management and citizen participation, and that it can do so on one ordinary server. The measured results (59 of 65 plates read in live video, 6.2 frames per second without a graphics card, answers within 350 ms over ten million detections and 500 simultaneous users) show that the design is practical, and the automated tests give confidence that its rules and security controls behave as specified. Most importantly, the system keeps working when the plate cannot be read or the network goes down, which are exactly the situations in which plate-only systems fail. The next step is a pilot at the gates of one society, with its own cameras and staff.
