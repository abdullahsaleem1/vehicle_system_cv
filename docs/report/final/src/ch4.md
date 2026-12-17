# System Design
> This chapter describes how IVVSP is built. It presents the architecture, the database design with its data dictionary, the data flow diagrams, the class diagram, and the activity, sequence and collaboration diagrams for every functional requirement, followed by the state transition, component and deployment diagrams and a table that links every requirement to its diagrams.

Design turns the requirements of Chapter 2 and the use cases of Chapter 3 into a structure that can be implemented. The diagrams in this chapter were generated from the project's own sources: the database diagrams from the SQLAlchemy models in the code, and the per-requirement diagrams from the same specification file that produced the requirement tables and use cases. This keeps the numbering and the content of FR-nn, UC-nn, AD-nn, SD-nn and CD-nn identical across the report.

## Introduction
IVVSP follows a layered, service-based design. The vision service and the back end are separate processes that communicate over HTTP, so the computer vision work can run on a different machine from the database, and several vision workers can feed one back end. Inside the back end, each functional area (authentication, zones, detections, alerts, cases, citizen services, review, governance, edge synchronisation) is a separate router module with its own tests. The two clients use the same documented REST API, which keeps the business rules in one place.

## System Architecture Diagram
Figure {fig+1} shows the architecture in three tiers. The presentation tier holds the React dashboard, the Expo citizen app and the generated OpenAPI documentation. The application tier is the FastAPI service, divided into modules for authentication and access control, zones and cameras, detections and re-identification, the rule engine, alerts and cases, citizen services, governance and the real-time hub; speech-to-text and the security functions are shared services within it. The AI tier holds the vision workers, the edge agent and the behaviour model bridge. PostgreSQL stores all structured data and a protected media store holds snapshots, evidence and audio.

![System architecture of IVVSP](../../diagrams/architecture.png){land}

Two design decisions are worth explaining. First, the vision workers never write to the database directly: they call the ingest endpoints with a machine token, so every detection passes through the same validation and rule checks. Second, the real-time hub uses PostgreSQL's notification mechanism to pass events between API worker processes, so a detection received by one worker reaches dashboards connected to any other worker. This is what allowed the API to scale from one to four processes without design changes.

## Entity Relationship Diagram
Figure {fig+1} shows the 22 tables of the database and their foreign keys. Each line connects a table holding a foreign key (N, the many side) to the table it references (1, the one side). The central entity is the detection: alerts point to the detection that caused them, cases link to alerts, reports, complaints and detections through the case_links table, and the watchlist, citizen vehicles and registry are all keyed on the normalised plate.

![Entity relationship diagram (22 tables)](../../diagrams/erd.png){land}

### Data Dictionary
The tables below describe the eighteen main tables column by column. Columns ending in _enc are encrypted with AES-256-GCM; the matching _index columns hold a keyed hash, so a CNIC or phone number can be looked up and kept unique without decrypting it. Timestamps are stored with time zone, and all identifiers except the audit log's sequence number are UUIDs.

@data_dictionary

## Data Flow Diagrams
The data flow diagrams show where data comes from, which processes transform it and where it is stored, without the detail of control flow.

### DFD Level 0
Figure {fig+1} treats IVVSP as a single process. Citizens send registrations, reports, complaints and plate checks and receive status, sightings and notifications. Zone admins and officers send alert actions, case updates and searches, and receive live detections and alerts. The super admin sends configuration and receives audit logs and health information. Cameras and edge devices send video, detections and offline batches, and the simulated registry supplies registration records.

![Data flow diagram, level 0 (context)](../../diagrams/dfd_level0.png){w=140}

### DFD Level 1
Figure {fig+1} opens the single process into eight: authenticate (1.0), process detections (2.0), evaluate rules (3.0), manage alerts (4.0), manage cases (5.0), citizen services (6.0), governance (7.0) and edge synchronisation (8.0). The data stores D1 to D8 correspond to groups of database tables. Every process also writes to the audit log, which is drawn once to keep the diagram clear.

![Data flow diagram, level 1](../../diagrams/dfd_level1.png){land}

## Class Diagram
Figure {fig+1} shows the twelve main domain classes with their key attributes, taken from the models in the code, and their main operations. Multiplicities follow the foreign keys: for example one zone has many cameras, one camera produces many detections, and one case has many pieces of evidence. The operations listed are implemented in the routers and the logic module rather than on the model classes themselves, which keeps the models simple data classes.

![Class diagram of the main domain classes](../../diagrams/class_diagram.png){land}

## Activity Diagrams
Activity diagrams show the order of actions and decisions in a process. Figure {fig+1} shows the per-frame activity of the vision pipeline, which underlies FR-16 to FR-18: a frame is read, vehicles are detected and tracked, plates are looked for on each track until a confident reading is found, and when a track ends or is confirmed a detection with plate, type, colour, appearance signature and snapshot is sent to the API.

![Activity diagram of the per-frame vision pipeline](../../diagrams/activity_vision_pipeline.png){w=120}

The nineteen activity diagrams that follow, AD-01 to AD-19, describe each functional requirement. Rounded boxes are actions, diamonds are decisions, the filled circle is the start and the ringed circle is the end; a crossed circle marks a flow that ends early on the "no" branch.

@design ad

## Sequence Diagrams
Sequence diagrams show which components exchange which messages, in time order. Three system-level sequences are shown first: a detection that matches the watchlist (Figure {fig+1}), a citizen's stolen plate report (Figure {fig+2}) and an edge camera recovering from a network outage (Figure {fig+3}).

![Sequence: vehicle detection to watchlist alert and owner notification](../../diagrams/seq_detection_alert.png){w=150}

![Sequence: citizen reports a stolen plate](../../diagrams/seq_citizen_report.png){w=150}

![Sequence: edge camera during a network outage](../../diagrams/seq_edge_sync.png){w=150}

The sequence diagrams SD-01 to SD-19 cover each functional requirement. Each shows the actor, the client, the API module and any other component involved.

@design sd

## Collaboration Diagrams
Collaboration (communication) diagrams carry the same information as sequence diagrams but emphasise which objects are linked rather than when the messages happen. Each diagram CD-01 to CD-19 below is derived from the matching sequence diagram: the objects are placed around the page, and every link lists the numbered messages that travel along it with an arrow for their direction.

@design cd

## State Transition Diagrams
Alerts and cases have explicit life cycles, enforced by the API.

An alert starts as new when a rule fires (Figure {fig+1}). An operator acknowledges it, may escalate it to a senior officer and finally closes it as resolved, or dismisses it as a false positive. Escalation is an operator action: the dashboard counts down 30 minutes on each unacknowledged alert as a reminder, and the operator escalates it with the Escalate button.

![State transition diagram of an alert](../../diagrams/state_alert.png){w=150}

A case starts as open (Figure {fig+1}), moves to in progress when an officer starts work, and to under review when the officer submits it. The admin either returns it with comments or closes it, which requires resolution notes; an admin can also close an open case directly if no action is needed, and can re-open a closed case. Any other transition is refused with an error.

![State transition diagram of an investigation case](../../diagrams/state_case.png){w=150}

## Component Diagram
Figure {fig+1} shows the code modules and their dependencies. In the API, routers depend on the shared modules for access control (deps), validation (schemas), business logic, real-time events, background jobs, cryptography, security and audit, and these depend on the SQLAlchemy models. In the vision service, the worker drives the pipeline, which uses the plate reader, the attribute estimator and the edge queue, and talks to the API through the client module. The model weights and the behaviour model are external components.

![Component diagram](../../diagrams/component.png){land}

## Deployment Diagram
Figure {fig+1} shows the deployment used for the demonstration: a single laptop runs PostgreSQL, the API with four worker processes, the vision workers and the edge agent, while the dashboard and the citizen app are opened from other devices on the same Wi-Fi network. For a city deployment the same components are separated: the database and API run on a server in a government data centre behind a TLS reverse proxy, and vision workers run on GPU machines near the cameras.

![Deployment diagram for the demonstration set-up](../../diagrams/deployment.png){land}

## ID Synchronisation Table
Table {tab+1} lists, for every functional requirement, the identifiers of its use case, activity, sequence and collaboration diagrams. Because all of these were generated from one specification file, the same number always describes the same behaviour.

@id_sync

## Chapter Summary
This chapter presented the design of IVVSP: a three-tier architecture, a 22-table relational database with its data dictionary, context and level-1 data flows, the domain classes, nineteen sets of activity, sequence and collaboration diagrams, the alert and case life cycles, the module structure and the deployment. Chapter 5 tests the system built from this design.
