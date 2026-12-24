# Introduction to the Problem
> This chapter sets out the problem that IVVSP addresses. It gives an executive summary of the finished system, states its purpose and objectives, defines the problem precisely, reviews five existing solutions, compares them in a competitive analysis, identifies the gaps they leave and describes the solution that was built to close those gaps.

The chapter moves from the general to the specific. It first describes the situation on Pakistani roads and why plate-only camera systems are not enough, then summarises what the project delivered, and finally builds the argument for each part of the proposed platform through a review of existing systems and a structured gap analysis.

## Introduction
Cities in Pakistan have grown quickly, and the number of vehicles on their roads has grown with them (Pakistan Bureau of Statistics, 2023). With more vehicles come more stolen cars and motorcycles, more cloned number plates, more hit-and-run incidents and more everyday traffic violations. Most surveillance still depends on closed-circuit television that people watch by hand. Watching hours of video is slow and tiring, and an operator who is tired misses things, so manual monitoring cannot be the only line of defence.

Automatic Number Plate Recognition (ANPR) helps, but only while the plate can be read. Poor street lighting, fast movement, motion blur, mud, broken plates and deliberately altered characters all defeat a plate reader. Pakistani plates add their own difficulty: provinces use different designs, many vehicles carry non-standard or hand-made plates, and motorcycles often have two-line plates. When the plate cannot be read, a plate-only system simply loses the vehicle.

The public side of road safety is also weak. A citizen who sees a suspicious car or loses a number plate has no single, trustworthy channel for telling the authorities, and no way of knowing what happened to the report. Authorities, in turn, have no one place where camera detections, citizen reports, watchlists, alerts and investigations come together.

Computer vision has matured enough to change this. Single-stage detectors such as YOLO find vehicles and plates in real time (Redmon et al., 2016; Jocher & Qiu, 2024), multi-object trackers follow each vehicle through a scene (Zhang et al., 2022), and appearance features allow the same vehicle to be recognised again in another camera (Liu et al., 2016). Combined in one platform, these techniques can identify a vehicle by more than its plate.

The Intelligent Vehicle Verification, Surveillance & Public Safety Platform using AI (IVVSP) was built in response to these problems. It joins AI-based vehicle identification, live monitoring, gate control, citizen reporting and case management into one system. It was planned for cities and then extended for gated towns, which own their gates and cameras and can therefore adopt it first.

### Background
Lahore, Karachi, Islamabad and Rawalpindi have all seen rising population and vehicle density over the last two decades, while traffic and policing work still rests heavily on manual effort. The Punjab Safe Cities Authority (PSCA) has installed thousands of cameras in Lahore with plate reading at chosen points (Punjab Safe Cities Authority, 2024). This was an important step, but its intelligence is mostly limited to reading plates. It does not re-identify vehicles by appearance, connect citizens to the surveillance data or manage investigations, and it stops working where the network fails.

Other countries show what is technically possible. The United Kingdom has run a national ANPR network for two decades, linked to police databases (National Police Chiefs' Council, 2023), and large Chinese city networks combine plate reading with attribute recognition and cross-camera tracking. These examples show that the approach is feasible, and they also show its risks: systems built without limits on retention and access raise serious privacy concerns.

IVVSP takes the useful ideas from these systems and adapts them to local needs: mixed and non-standard plate formats, many motorcycles and rickshaws, poor night lighting, unreliable networks and a public that mostly owns smartphones but varies widely in reading and writing skill.

### Gated Towns
A growing share of city families live in gated housing societies. A large society has several gates, thousands of houses and its own security staff, but the gates often work separately: a guard writes visitors in a register or gives out a card, another gate cannot see that entry, and nobody can say quickly which visitors are still inside. A society is also a place where a platform like IVVSP can really be installed, because one owner controls the gates, the cameras and the staff. For this reason the final phase of the project added societies, gates, visits, residents, visitor passes and the staff roles that a society needs. All towns, people and vehicles in the demonstration are invented.

### Problems Inside the Towns
A gate is only the entrance. To decide what the platform should do inside a town, the team read news reports of 2024 to 2026 about housing societies in Lahore. Five problems came up again and again:

- **The same car comes back.** In October 2024 a gang robbed four houses in 20 days and drove a Honda Civic with fake number plates each time (Chaudhry, 2024). A search by plate cannot connect such robberies; the look of the car can.
- **Dangerous driving kills on the roads of the towns.** In October 2026 three young men died when a car race inside a society ended in a crash (The Current, 2026).
- **Vehicles disappear.** Police records for Lahore count 5,421 stolen motorcycles in 2026 up to December 22, and another 152 taken at gunpoint (Daily Pakistan, 2026).
- **The plate cannot be trusted.** In a campaign of 2026, the traffic police of Lahore acted against more than 34,000 vehicles because of their plates. Of these, 15,974 had no plate or an "Applied For" plate, and 9,218 had bent, damaged or hidden plates (The Nation, 2026).
- **Nobody can show that the security works.** In May 2026 the police of Lahore ordered an audit of all housing societies. It asks for cameras that are installed and watched, trained guards, records of residents, and logs of visitors with entries and exits (Pakistan Observer, 2026).

These reports are not statistics, and newspapers prefer serious cases. They do show what a security office is asked after an incident: what happened, which vehicle was involved, and where is it now? Five functions were built to answer that: a search for the vehicles near an incident, a response to accidents and dangerous driving, protection for parked and stolen vehicles, calls for help and complaints with a deadline, and a report on the state of the security. They work from street cameras alone, because some societies have no closed boundary.

## Executive Summary
IVVSP is a complete, working platform made of six parts. A vision service reads camera video, detects and tracks vehicles with YOLO11 and ByteTrack, finds plates with a detector fine-tuned on Pakistani plates and lets several readers vote on the text. It also records the type, colour, body, make and model of a vehicle and a 512-value appearance signature for matching, and watches the road for accidents, wrong-way driving and stopping. A FastAPI back end stores everything in PostgreSQL, runs the alert rules (watchlist, cloned plate, plate on the wrong vehicle, speed, unusual gate visit, behaviour, citizen report, moved vehicle) and offers 145 documented API paths and a WebSocket feed.

Staff use a React dashboard with seven roles: super admins run the platform; society admins run one society; zone admins handle alerts, citizen reports, watchlists and cases in their zones; operators watch the control room; guards run the gate log and visitor passes; officers investigate the cases assigned to them; and auditors read the records. Citizens use an app or a website, in English or Urdu, to check a plate, report suspicious vehicles and stolen plates, file traffic complaints by text or voice, register their vehicles, make visitor passes and follow their reports. They can also lock a parked vehicle, report it stolen with one tap and call the security staff for help. A public site presents the platform and links to both. An edge agent queues detections at the gate when the network fails and uploads them when it returns.

For incidents inside a town, staff enter a place and a time and see which vehicles were there, with the reasons to check some of them first. Accidents and calls for help sound an alarm on every page of the dashboard. Reports and complaints carry a deadline and show staff what the nearby cameras saw. A security report sums up whether the cameras, the records and the answer times are in order.

Security was treated as a requirement, not an extra: two-factor sign-in for admins, emailed codes for citizens, account lockout, a separate key for every camera, encrypted personal data, a hash-chained audit log, rate limiting and configurable retention. The system was tested with <<TOTAL>> automated tests and measured on real traffic video, a set of plate photographs and a database of ten million detections. The key results are summarised in Table {tab+1}.

Table: Key results of the delivered system {w=45,55}
| Measure | Result |
| Exact plate reads on 46 photographs of Pakistani plates | 43 of 46 (93.5%); 96.9% of characters correct |
| Plates of passing vehicles in live video, two fixed cameras | 59 of 65 (90.8%), on video not used for tuning |
| Same vehicle found at the second camera by its look alone | Right answer first in 105 of 108 searches |
| Vision pipeline speed, 1080p video, four-core processor, no graphics card | 6.2 frames per second (161 ms per frame) |
| API under 500 simulated users | 216 requests/s, 95th percentile 41 ms, 0% errors |
| Exact plate search over 10 million detections | 16.7 ms (48.4 s before indexing) |
| Voice complaint transcription | 92.7% word accuracy; 86.7% correct category |
| Offline gate computer | 72 hours of events (6,000 vehicles) kept and sent with no loss and no duplicates |
| Automated tests | <<TOTAL>> tests, all passing |

## Purpose of the System
The purpose of IVVSP is to give Pakistani cities a dependable and secure way to verify vehicles and act on vehicle-related incidents. It serves two groups: the authorities and the security staff of societies, who need one operational dashboard for monitoring, alerts, watchlists and investigations, and citizens, who need a simple, private and accountable channel for checking vehicles and reporting incidents.

The purpose can be broken into seven parts:

- **Better identification.** Identify vehicles by plate, type, colour, make and appearance together, follow them between cameras and detect plates that appear in two places at once.
- **Citizen participation.** Let the public report suspicious vehicles, lost or stolen plates and traffic problems from their phones, with photographs and voice notes, and see what happened to each report.
- **Efficient administration.** Carry every incident from the first alert through assignment, investigation and review to a recorded closure, with less paperwork and faster response.
- **Evidence for decisions.** Turn the detection data into trends, hotspots and statistics that help authorities decide where to place people and cameras.
- **Safer gates.** Know who enters and leaves a society through any of its gates, welcome expected visitors quickly and notice unusual visits.
- **Answers after an incident.** Find out which vehicles were near a robbery, a theft or an accident, and where they are now.
- **Resilience.** Keep detecting during network outages and upload the backlog without loss when the connection returns.

## Objectives
The project had eight objectives, set in Phase 1. Each one is measurable and maps to requirements in Chapter 2; Chapter 7 reports how far each was met.

1. **Multi-signal vehicle identification.** Combine plate reading with vehicle type, colour, make and model and appearance-based re-identification so that vehicles can be followed when plates are unreadable, damaged or altered.
2. **Real-time surveillance dashboard.** Provide a role-based web dashboard with a live detection feed, alerts, watchlists, maps and statistics that update within seconds.
3. **Citizen mobile application.** Let citizens check a plate, report suspicious vehicles with evidence, report lost or stolen plates, register their vehicles and file traffic complaints.
4. **Suspicious activity and clone detection.** Raise alerts automatically for watchlist matches, plates seen at two places too far apart for the time between them, unusual driving behaviour and suspicious-vehicle reports from citizens.
5. **Structured case management.** Support the full life of an investigation (open, in progress, under review, closed) with assignment, notes, evidence and a complete audit trail.
6. **Offline and edge operation.** Keep detecting when the network is down and synchronise all queued events, without duplicates, when it returns.
7. **Secure and scalable architecture.** Build a back end with role-based access, two-factor sign-in, encrypted personal data, audit logging and indexes that keep queries fast at millions of records.
8. **Voice-based complaints.** Let citizens describe an incident by speaking; transcribe the recording and suggest a complaint category automatically.

The final phase added a ninth goal: make the platform ready for gated towns, with several gates for each society, visits, residents, visitor passes, seven staff roles, a public website and an installation that runs on one server. It also added the five functions for problems inside the towns that Section 1.1.3 describes.

## Problem Statement
The problem can be stated in one sentence: the vehicle surveillance used in Pakistani cities identifies vehicles only by their plates, works in isolation from citizens and investigators, and fails when the plate or the network fails. This general statement breaks down into four specific problems.

- **P1. Plate-only identification.** A blurred, dirty, damaged or altered plate leaves a vehicle untraceable, and a cloned plate makes two vehicles look like one.
- **P2. No link between the public and the data.** Citizen reports are handled separately from camera evidence, so they cannot be checked against what the cameras saw, and citizens rarely learn the outcome.
- **P3. No managed investigation.** Alerts are raised but are not carried through assignment, evidence collection, review and closure with a record of who did what.
- **P4. Fragile and opaque operation.** Systems stop when the network drops, and they do not show clearly who accessed personal data, how long it is kept or whether records have been altered.

A useful solution must therefore identify vehicles by several signals, join camera data, citizen reports and investigations in one place, keep working offline, and protect personal data in a way that can be audited.

## Existing Solutions
Five systems were reviewed to understand what already exists: two from Pakistan, two large international networks and one commercial product. Each is described below with its strengths and its limits relative to the problem statement.

### Punjab Safe Cities Authority Platform
The PSCA platform has operated in Lahore since 2016 and is the largest public investment in city surveillance in Pakistan. It connects thousands of cameras to a central command centre and reads plates at selected points, checking them against government registration records (Punjab Safe Cities Authority, 2024). Its AI use is centred on plate reading: it does not recognise vehicle attributes or re-identify vehicles by appearance, it does not let citizens report incidents into the surveillance data, and it has no structured case workflow. It depends on a constant network connection.

### Pakistan Integrated Public Safety System
The complaint system run under the Punjab Information Technology Board lets citizens lodge complaints through a web portal, which routes them to the relevant police division. It is not connected to any camera system: complaints are handled manually, there is no automatic cross-checking against surveillance evidence, there is no dedicated mobile app for vehicle incidents, and it does not accept photographs or voice notes as part of a structured vehicle report.

### UK National ANPR Infrastructure
The United Kingdom's national ANPR network is one of the most mature in the world. It processes tens of millions of plate reads every day and is linked to the Police National Computer, so stolen, uninsured and wanted vehicles are flagged automatically (National Police Chiefs' Council, 2023). Its strength is scale and integration. It does not, however, identify vehicles by appearance or attributes, and it offers no channel for the public.

### Skynet and Sharp Eyes Networks
China's Skynet and Sharp Eyes programmes combine plate reading, attribute recognition, face recognition and cross-camera tracking over millions of cameras. They show what large-scale computer vision can do. They also raise serious civil liberty and privacy concerns, and their cost and infrastructure needs are far beyond what a Pakistani municipality could deploy, so they serve as a technical reference rather than a model.

### OpenALPR and Rekor Scout
OpenALPR, now sold as Rekor Scout, is a widely used commercial product with strong plate and vehicle recognition. According to its documentation it reads plates and recognises body type, colour, about 120 makes, more than 2,000 models and the direction of travel. It searches by these details, alerts on hot lists and sends webhooks to other systems. Its results can be hosted in the cloud or, with the enterprise plan, on the customer's own server (Rekor Systems, 2026). It served as the reference product for the final phase of this project. Its documentation describes no visitor passes, no app or website for citizens, no case management and no matching of a vehicle without a plate between cameras. With its smaller plans, vehicle data is stored in a foreign cloud.

## Competitive Analysis
Table {tab+1} compares the five systems with IVVSP on twelve capabilities. "Partial" means the capability exists in a limited form, for example a web complaint form without camera integration. The entries rest on public documents of each system, so a "No" means that no such feature is described there.

Table: Competitive analysis of existing solutions and IVVSP {w=25,12,12,12,12,12,15}
| Capability | PSCA | PIPS | UK NAIRI | Skynet | Rekor Scout | IVVSP |
| Plate reading (ANPR) | Yes | No | Yes | Yes | Yes | Yes |
| Vehicle type and colour | No | No | No | Yes | Yes | Yes |
| Make and model | No | No | No | Yes | Yes (2,000+ models) | Partial (33 models) |
| Re-identification across cameras | No | No | No | Yes | No | Yes |
| Cloned plate detection | No | No | Partial | Yes | No | Yes |
| Citizen mobile app | Partial | Partial | No | No | No | Yes |
| Gate visits, residents and visitor passes | No | No | No | No | No | Yes |
| Voice reporting | No | No | No | No | No | Yes |
| Case management | No | Partial | No | Yes | No | Yes |
| Watchlist management | Yes | No | Yes | Yes | Yes | Yes |
| Offline / edge operation | No | No | No | Partial | Partial | Yes |
| Data kept under local control | Yes | Yes | Yes | Yes | Partial | Yes |

The five systems were chosen for their vehicle recognition and their size. Apps made for Pakistani societies are a different group. One of them, SecureSphere, offers plate reading at the entrance, calls for help and complaints (SecureSphere, n.d.). Its public pages do not mention a search for the vehicles near an incident, matching by appearance or accident detection.

No reviewed system covers all twelve capabilities, and IVVSP recognises far fewer models than Rekor Scout. The systems with the broadest technical coverage either lack public participation and privacy controls or cannot realistically be deployed in Pakistan, while the local systems lack the AI and workflow features. IVVSP is designed to bring these capabilities together in one affordable platform.

## Gap Analysis
Table {tab+1} turns the review into twelve specific gaps and records how IVVSP addresses each one. The gaps are numbered G-01 to G-12 so that later chapters can refer to them.

Table: Gap analysis of existing solutions and the IVVSP resolution {w=8,22,35,35}
| ID | Gap | Limitation in existing systems | IVVSP resolution |
| G-01 | Identification depends only on a readable plate | PSCA, NAIRI and Rekor Scout lose a vehicle whose plate is hidden, damaged or cloned. | Plate reading is combined with vehicle type, colour, make and model and a 512-value appearance signature, so a vehicle can be found by its look or by a description in words. |
| G-02 | No cloned plate detection | No deployed Pakistani system notices the same plate at two places too far apart for the time between them. | Every detection is checked against the plate's previous sighting and its registration record; an impossible journey or a different vehicle raises an alert. |
| G-03 | Citizens are not connected to surveillance data | PIPS handles complaints separately; PSCA and NAIRI have no public interface. | Citizen reports are stored with the detections, automatically cross-checked against recent sightings of the same plate, and followed by the citizen on a timeline. |
| G-04 | No voice reporting | Every system requires typed input, which excludes people with limited literacy. | The app records a voice note; the server transcribes it and suggests a complaint category. |
| G-05 | No managed case life cycle | Alerts are raised but not carried through investigation and closure. | Cases move through open, in progress, under review and closed, with assignment, notes, evidence and a timeline. |
| G-06 | No offline operation | Detection and alerting stop when the network fails. | An edge agent queues detections locally and uploads them in de-duplicated batches when the link returns. |
| G-07 | Data sovereignty and privacy risk | Cloud plans of commercial services store vehicle data abroad. | The platform is self-hosted; personal data is encrypted, retention is configurable and every action is audited. |
| G-08 | No analytics for decisions | Existing local systems give no trends or hotspots. | The dashboard shows detection trends, alert summaries, hotspots and travel paths. |
| G-09 | Gates work separately | None of the reviewed systems describes joining several gates of a society into one record of visits. | Entries and exits at any gate form one visit; residents make visitor passes, and an unusual visit raises an alert. |
| G-10 | Recordings give no answer after an incident | Somebody has to watch hours of video, and a car that returns with another plate is not recognised. | A search by place and time lists the vehicles that were near, with reasons, and connects them with earlier incidents by plate and by look. |
| G-11 | Owners learn of a theft too late | A stolen vehicle is looked for only after a report has been written and handled. | The owner locks the parked vehicle in the app, is asked when a camera sees it move, and puts it on the watchlist with one tap. |
| G-12 | Calls and complaints end without an answer | Apps for societies take calls and complaints, but their public pages describe no link to the vehicles that the cameras saw. | A call shows the caller's place and the vehicles around it. A complaint has a deadline, shows what the cameras saw and can be sent back once. |

These twelve gaps define the scope of the platform and connect the problem described in this chapter to the requirements in Chapter 2.

## Proposed Solution
IVVSP is organised in three tiers. The AI tier turns video into structured detections, the service tier stores and reasons about them, and the presentation tier gives staff and citizens their own interfaces. An edge component extends the AI tier to sites with unreliable networks. The subsections below describe each part as it was built.

### AI and Machine Learning Tier
The vision service processes each camera stream frame by frame. YOLO11 (medium) detects cars, motorcycles, buses and trucks, and ByteTrack assigns each vehicle a track so it is counted once. For every track, a plate detector fine-tuned on Pakistani plates finds the plate, and up to three readers vote on its text: a compact recogniser trained by the team on Pakistani plates, a recogniser trained on plates of many countries, and EasyOCR when the first two differ. A fourth reader, also trained by the team, helps with the two-line plates of motorcycles. Readings from several frames are combined, and the result must match a Pakistani plate pattern before it is accepted. The best picture of the vehicle goes to an image model (OpenCLIP), whose output is read by small heads trained by the team: colour, body type, make and model, and a 512-value signature for finding the same vehicle at another camera. The behaviour model watches the same tracks on lanes that staff draw on the picture, and reports wrong-way driving and stopping where it is not allowed. A separate network looks at the whole picture for crashes and raises an alarm.

### Back-End Services Tier
The back end is a FastAPI application backed by PostgreSQL 17. It offers 145 documented REST paths and a WebSocket channel that pushes new detections, alerts and gate passages to the dashboard as they happen. Every incoming detection is checked against the rules: active watchlist entries, cloned-plate journeys, vehicles that do not match their plate's record, the zone's speed limit, and citizens' registered vehicles, whose owners are notified of each sighting. At gates it also updates the visit of the vehicle. Repeated sightings join the open alert instead of filling the queue, and an alert that nobody acknowledges within 30 minutes is escalated. Permissions limit each staff member to their society, zones or gates, and every significant action is written to a hash-chained audit log. Notifications also go to phones, and signed webhooks pass events to other systems such as a barrier controller.

### Web Administrative Dashboard
The React dashboard is the operations centre. It provides a live camera wall and detection stream, an alert queue with acknowledgement and automatic escalation, a patrol page for phones, a search for the vehicles near an incident, a response page for accidents, a security report, a gate log with the vehicles inside, visitor passes and residents, citizen report review, watchlist management, vehicle tracking by plate or by description, case management, society, gate, zone and camera configuration, user management, roles and permissions, webhooks, audit logs, privacy settings and a help guide that opens from every page. Each role sees only the modules that its permissions allow.

### Citizen App and Website
The citizen app is built with Expo (React Native), so the same code runs on Android and iOS and as a website, in English and Urdu. Citizens register with consent and confirm their email, and every sign-in is confirmed with an emailed code. They can check a plate, report a suspicious vehicle with photos, report a lost or stolen plate with proof of ownership, file a traffic complaint by text or voice, register their own vehicle for monitoring, lock it while it is parked, call security for help, make visitor passes as a resident, read area advisories and follow each report on a timeline.

### Public Website
A separate public site presents the platform in English and Urdu, takes requests for a demonstration and for deletion of data, and links to the citizen website and the staff dashboard. It is plain HTML, so it loads quickly and has very little that can be attacked.

### Edge and Offline Operation
At sites with unreliable connectivity, the vision worker runs with an edge agent that writes each detection to a local SQLite queue before trying to send it. When the central API cannot be reached, the queue keeps growing; when the link returns, the agent uploads it in batches of up to 200, and the server ignores any event it has already received. No detection is lost and none is counted twice.

### Installation
The whole platform installs on one server with Docker: the database, the API, the three websites with HTTPS certificates and, if wanted, the camera programs. A set-up script writes the settings and a check script confirms that everything answers.

## Chapter Summary
This chapter described the problem that IVVSP addresses: plate-only surveillance that fails when plates or networks fail, and that leaves citizens and investigators disconnected from the data. It summarised the delivered platform, stated its purpose and objectives, reviewed five existing systems, compared them on twelve capabilities and identified twelve gaps. The proposed solution, a vision service, a FastAPI and PostgreSQL back end, a React dashboard, a citizen app and website, a public site and an edge agent, addresses each gap. Chapter 2 turns this solution into precise requirements.
