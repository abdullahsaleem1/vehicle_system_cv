# Software Requirements Specification
> This chapter specifies what IVVSP must do and how well it must do it. It defines the purpose and scope of the system and its vocabulary, describes the product, its users and its operating environment, and then lists the 28 functional requirements and the system requirements (hardware, software and non-functional) against which the system was designed and tested.

The specification follows the usual structure of a software requirements specification. Section 2.1 introduces it, Section 2.2 describes the product as a whole and Section 2.3 lists the specific requirements. Every functional requirement carries an identifier (FR-01 to FR-28) that is reused by the use cases in Chapter 3, the design diagrams in Chapter 4 and the test cases in Chapter 5.

## Introduction
This section explains why the specification exists, what part of the world the system covers and what the technical terms used in the rest of the report mean.

### Purpose
This specification records, in one place, every requirement that IVVSP must satisfy. The development team used it to design and build the system, the supervisor used it to review progress, and the testing in Chapter 5 checks the system against it. It contains 28 functional requirements and 31 system requirements, each traceable to the objectives in Chapter 1. FR-01 to FR-19 and the system requirements come from the Phase 1 specification; FR-20 to FR-23 were added when the platform was extended to gated towns, and FR-24 to FR-28 when it was extended from the gates to the whole town.

### Scope
IVVSP consists of five software components: a vision service that detects, tracks, reads and describes vehicles in camera video; a FastAPI back end with a PostgreSQL database that stores the data, applies the rules and enforces security; a React web dashboard for the seven staff roles; an Expo app for citizens that also runs as a website; and a public website. An edge agent extends the vision service to sites with unreliable networks.

Buying and installing cameras, telecommunication links and an official connection to the national vehicle registration database are outside the scope of this project. In their place, the system reads recorded or live video streams and uses a simulated vehicle registry that has the same role and fields as the real one.

### Definitions, Acronyms and Abbreviations
Table {tab+1} defines the terms and abbreviations used in this report.

Table: Definitions, acronyms and abbreviations {w=22,78}
| Term | Definition |
| ANPR | Automatic Number Plate Recognition: finding and reading vehicle number plates in images or video. |
| API | Application Programming Interface: the set of operations through which software components talk to each other. |
| ByteTrack | A multi-object tracking method that links detections of the same object across video frames. |
| CNIC | Computerised National Identity Card, the national identity document of Pakistan. |
| CNN | Convolutional Neural Network: a deep learning model suited to images. |
| DFD | Data Flow Diagram: a picture of how data moves through a system. |
| Edge agent | The part of the vision service that keeps working on site during a network outage and uploads its queue later. |
| ERD | Entity Relationship Diagram: a model of the database tables and their relationships. |
| FastAPI | The Python web framework used for the IVVSP back end. |
| FR / NFR / SR | Functional requirement / non-functional requirement / system requirement. |
| Incident | A robbery, theft, accident or other event with a place and a time, around which staff search for vehicles. |
| JWT | JSON Web Token: a signed token that carries a user's identity and role. |
| OpenCLIP | An open image model that turns a picture into numbers describing its content; used here to read vehicle details. |
| OCR | Optical Character Recognition: turning an image of text into characters. |
| OTP / TOTP | One-time password; time-based one-time password from an authenticator app (RFC 6238). |
| Parked lock | A switch in the citizen app. While it is on, the owner is asked whenever a camera sees the vehicle move. |
| PII | Personally Identifiable Information, such as a CNIC or phone number. |
| PostgreSQL | The relational database used to store all IVVSP data. |
| RBAC | Role-Based Access Control: what a user may do depends on the role assigned to them. |
| Re-ID | Vehicle re-identification: recognising the same vehicle again, in the same or another camera, from its appearance. |
| REST | Representational State Transfer: a style of web API built on standard HTTP methods. |
| RTSP | Real Time Streaming Protocol, used by IP cameras to deliver video. |
| Society | A gated housing town with its own zones, gates, staff and residents. |
| SOS | A call for help that a citizen sends to the security staff from the app. |
| SRS | Software Requirements Specification (this chapter). |
| Visit | The time a vehicle spends inside a society, from its entry at any gate to its exit at any gate. |
| Webhook | A message that the server sends to another system when something happens. |
| WebSocket | A long-lived connection over which the server pushes live events to the dashboard. |
| YOLO | You Only Look Once: a family of fast single-stage object detectors; IVVSP uses YOLO11. |

## Overall Description
This section looks at the product as a whole: where it fits, what it does, who uses it, where it runs and what limits its design.

### Product Perspective
IVVSP is a new, self-contained system. It receives video from cameras over RTSP or from recorded files, and it checks plates against a vehicle registry that, for this project, is simulated. Internally, the vision service sends detections to the back end over HTTP; the back end stores them in PostgreSQL, applies the alert rules and pushes events to connected dashboards over WebSockets; the dashboard and the mobile app use the same REST API. The architecture diagram in Section 4.2 shows this structure.

### Product Functions
The main functions of the system are summarised below.

- **Plate reading:** detect and read Pakistani plates in live video, combining several frames for a confident reading.
- **Vehicle attributes:** record the type (car, motorcycle, bus, truck), colour, body type and, when sure, the make and model of every detected vehicle, and find vehicles from a description in words.
- **Re-identification:** store an appearance signature for each vehicle and find similar sightings across cameras.
- **Alert rules:** raise alerts for watchlist hits, cloned plates, plates on the wrong vehicle, speed, unusual gate visits, wrong-way driving and stopping, and suspicious-vehicle reports, and escalate alerts that nobody answers.
- **Accidents and dangerous driving:** alarm the staff of the zone when a camera sees a possible accident, guide the response, find vehicles that left the scene, and list repeat drivers and dangerous roads.
- **Incident search:** list the vehicles that were near a place at a time, put those with a reason for suspicion first, and connect incidents that share a vehicle.
- **Stolen vehicles:** let owners lock a parked vehicle, ask them when it moves, and look for it everywhere as soon as they report it stolen.
- **Calls for help:** show the place of a caller to the control room, with an alarm, and show the caller that somebody is coming.
- **Security report:** show whether cameras, gates, records and answer times are in order, as a page and as a PDF.
- **Gates and visits:** log entries and exits at every gate of a society, join them into visits, and show who is inside.
- **Residents and passes:** approve residents, who can make passes for their visitors.
- **Administrative dashboard:** live monitoring, alerts, citizen reports, watchlist, tracking, cases, zones, users, roles, audit and privacy.
- **Citizen app and website:** plate check, suspicious and stolen plate reports, voice complaints with a deadline, vehicle monitoring, visitor passes and advisories, in English and Urdu.
- **Connections:** phone notifications and signed webhooks to other systems.
- **Edge operation:** local queueing during outages and duplicate-free upload afterwards.

### User Classes and Characteristics
IVVSP has eight human user classes and two system actors, described in Table {tab+1}.

Table: User classes and their characteristics {w=20,50,30}
| User class | Responsibilities | Technical skill |
| Super Admin | Runs the platform: societies, zones and cameras, staff accounts, permissions, privacy rules and retention, system health. | High; IT or command-centre staff. |
| Society Admin | Runs one society: its gates, zones, cameras and staff, and everything a zone admin does, in all its zones. | Moderate; society office. |
| Zone Admin | Handles alerts, citizen reports, watchlists, residents and cases in one or more zones; assigns officers and approves case closure. | Moderate; operational supervisor. |
| Operator | Watches the control room: live video, alerts and vehicle searches, for which a reason must be given. | Basic; trained operator. |
| Guard | Runs the gate log and visitor passes at chosen gates. | Basic; works on a phone or tablet. |
| Officer | Investigates assigned cases, adds notes and evidence, sends cases for review. | Basic; field officer. |
| Auditor | Reads the audit log, gate log and citizen reports of a society, and changes nothing. | Moderate; office staff. |
| Citizen | Checks plates, calls for help, submits reports and complaints, registers and locks vehicles, follows outcomes. | Varies widely; voice input is offered. |
| AI Engine | The vision service: detects, reads and describes vehicles and sends detections. | System actor. |
| Edge Device | A site running the vision worker with a local queue. | System actor. |

### Operating Environment
The system was developed and tested in the environment below, which is also the environment used for the project demonstration.

- **Server:** Windows 11 or Linux; Python 3.12; PostgreSQL 17; FastAPI served by Uvicorn (one to four worker processes).
- **AI hardware:** a four-core processor for each camera, or an NVIDIA GPU with CUDA for several cameras. Development used a laptop with an NVIDIA Quadro T2000 (4 GB); the final version was measured on a four-core server without a graphics card.
- **Server software:** Docker with Compose, or the same parts installed by hand.
- **Web client:** current versions of Chrome, Edge or Firefox on a desktop or laptop screen.
- **Citizen client:** Android or iOS through Expo, or a web browser.
- **Network:** HTTPS and WebSockets between components; RTSP or local files for video; the edge agent covers outages.

### Design and Implementation Constraints
The following constraints shaped the design:

- **Open-source stack.** Only free and open-source frameworks and models are used, so the system can be built and run within an academic budget.
- **Modest hardware.** The vision pipeline must run on a 4 GB laptop GPU or a four-core processor; this ruled out large models and led to small heads on one shared image model.
- **Data sovereignty.** All data stays on servers controlled by the deploying authority; no vehicle or citizen data is sent to foreign cloud services.
- **Pakistani plates.** The reader must handle provincial designs, one-line and two-line plates and the letter-and-digit patterns used in Pakistan.
- **Privacy law.** Personal data must be minimised, protected and deleted on schedule, in line with the direction of the draft Personal Data Protection Bill (Ministry of Information Technology & Telecommunication, 2023).

### Assumptions and Dependencies
The design assumes the following:

- Camera streams or recordings of real traffic are available; the project used recorded Lahore traffic video.
- A simulated registry stands in for the national vehicle registration database during the project.
- Normal operation has a working network; the edge agent covers outages.
- Public datasets of Pakistani plates, supplemented by the team's own labelled images, are enough to fine-tune the plate detector and train the plate recogniser.
- An email (SMTP) account is available for sending sign-in codes in production; in development the codes are logged instead.

## Specific Requirements
This section lists the requirements in detail: first the functional requirements, then the system requirements.

### Functional Requirements
Tables {tab+1} to {tab+28} give the 28 functional requirements in a common format: identifier, name, description, input, output and basic workflow. Each requirement has a use case with the same number in Chapter 3 (FR-01 corresponds to UC-01) and an activity, sequence and collaboration diagram with the same number in Chapter 4.

@fr_tables

### System Requirements
Table {tab+1} lists the system requirements. SR-01 to SR-06 are hardware and software requirements; SR-07 to SR-31 are the non-functional requirements carried forward from Phase 1 (NFR-01 to NFR-25), restated where the technology changed (Section 6.3 explains the changes). Each has a measurable minimum specification, and Chapter 5 reports the result of checking it.

Table: System requirements {w=9,19,44,28}
| ID | Category | Requirement | Minimum specification |
| SR-01 | Hardware | Server for the API and database. | 4-core CPU, 16 GB RAM, 50 GB SSD. |
| SR-02 | Hardware | Computer for the vision service. | 4 processor cores and 2 GB of memory for each camera, or an NVIDIA GPU with 4 GB for several cameras. |
| SR-03 | Hardware | Citizen device. | Smartphone with Android 10 or iOS 15 and a camera, or any modern browser. |
| SR-04 | Software | Server software. | Docker with Compose, or Python 3.12 and PostgreSQL 17 on Windows 11 or Linux. |
| SR-05 | Software | Staff client. | Current Chrome, Edge or Firefox; screen at least 1366 pixels wide. |
| SR-06 | Software | Email delivery. | An SMTP account for sign-in codes in production. |
| SR-07 | Non-functional (performance) | The vision pipeline shall process a 1080p frame quickly enough for real time (NFR-01). | At most 200 ms per frame. |
| SR-08 | Non-functional (performance) | The dashboard shall show its first view quickly (NFR-02). | At most 3 s on a broadband connection. |
| SR-09 | Non-functional (performance) | The API shall serve many simultaneous users (NFR-03). | 500 concurrent users with 95th-percentile response at most 500 ms. |
| SR-10 | Non-functional (performance) | A plate status check shall answer quickly (NFR-04). | At most 5 s end to end. |
| SR-11 | Non-functional (security) | Traffic between clients and server shall be encrypted (NFR-05). | TLS 1.2 or higher at the reverse proxy in deployment. |
| SR-12 | Non-functional (security) | Passwords shall be hashed and never stored in plain text (NFR-06). | bcrypt with cost factor at least 12. |
| SR-13 | Non-functional (security) | Users shall reach only what their role and zone allow (NFR-07). | No cross-role or cross-zone access in tests. |
| SR-14 | Non-functional (security) | Sessions shall expire and be revocable (NFR-08). | Access token 60 min, refresh token 7 days, server-side revocation; two-factor sign-in for admins. |
| SR-15 | Non-functional (security) | Public endpoints shall be rate limited (NFR-09). | 100 requests per minute per IP; HTTP 429 beyond. |
| SR-16 | Non-functional (reliability) | The central system shall be highly available (NFR-10). | 99.5% uptime per 30 days in deployment. |
| SR-17 | Non-functional (reliability) | The edge agent shall not lose detections during outages (NFR-11). | 72 hours of detections kept; zero loss and zero duplicates after reconnection. |
| SR-18 | Non-functional (reliability) | The database shall be backed up and recoverable (NFR-12). | Daily backup; full restore within 4 h. |
| SR-19 | Non-functional (usability) | A new citizen shall register and report quickly (NFR-13). | Within 5 minutes without help. |
| SR-20 | Non-functional (usability) | Voice complaints shall be transcribed accurately (NFR-14). | At least 85% word accuracy. |
| SR-21 | Non-functional (usability) | The dashboard shall include help (NFR-15). | Searchable in-app guide, and a short help text on controls of every page. |
| SR-22 | Non-functional (scalability) | The API shall scale out without design changes (NFR-16). | More worker processes or servers behind a load balancer. |
| SR-23 | Non-functional (scalability) | Queries shall stay fast on large data (NFR-17). | At most 500 ms at 10 million detections. |
| SR-24 | Non-functional (scalability) | New zones and cameras shall be added from the UI (NFR-18). | No code change; under 15 minutes. |
| SR-25 | Non-functional (maintainability) | The code shall be tested automatically (NFR-19). | At least 70% statement coverage on the API. |
| SR-26 | Non-functional (maintainability) | The API shall be documented (NFR-20). | Every endpoint in an OpenAPI 3 specification. |
| SR-27 | Non-functional (availability) | Super admins shall see system health (NFR-21). | CPU, memory, API latency and cameras, refreshed every 30 s. |
| SR-28 | Non-functional (portability) | The citizen app shall run on common phones (NFR-22). | Android and iOS through Expo, and the web. |
| SR-29 | Non-functional (portability) | The system shall be easy to install (NFR-23). | Docker Compose with scripted set-up and check. |
| SR-30 | Non-functional (privacy) | Personal data shall be encrypted at rest (NFR-24). | AES-256 for CNIC, phone and owner names. |
| SR-31 | Non-functional (privacy) | Data shall be deleted on schedule (NFR-25). | Unlinked detections 90 days; closed cases archived after 180 days; finished reports 365 days; configurable. |

## Chapter Summary
This chapter specified IVVSP. It defined the system's purpose, scope and vocabulary, described its users and environment, and listed 28 functional requirements and 31 system requirements with measurable targets. Chapter 3 analyses each functional requirement as a use case.
