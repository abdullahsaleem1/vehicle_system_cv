=== Title
title: Intelligent Vehicle Verification, Surveillance & Public Safety Platform using AI
logo: img/uol_logo.png
info: Project ID: F25-37
info: Session: BSSE Spring 2023 to 2027
info: Project Advisor: Muhammad Jehanzeb
info: Submitted By
info: Abdullah Saleem (70135356)
info: Areebah Mushtaq (70143646)
info: Muhammad Faizan (70141751)
dept: Department of Software Engineering
dept: The University of Lahore, Lahore, Pakistan

=== Declaration
We have read the project guidelines and we understand the meaning of academic dishonesty, in particular plagiarism and collusion. We hereby declare that the work we submitted for our Final Year Project, entitled "Intelligent Vehicle Verification, Surveillance & Public Safety Platform using AI", is original work and has not been printed, published or submitted before as a Final Year Project, research work, publication or any other documentation.

Group Member 1 Name: Abdullah Saleem    SAP No: 70135356    Signature: ..............................

Group Member 2 Name: Areebah Mushtaq    SAP No: 70143646    Signature: ..............................

Group Member 3 Name: Muhammad Faizan    SAP No: 70141751    Signature: ..............................

=== Statement of Submission
This is to certify that Abdullah Saleem (SAP No. 70135356), Areebah Mushtaq (SAP No. 70143646) and Muhammad Faizan (SAP No. 70141751) have successfully submitted the Final Year Project named "Intelligent Vehicle Verification, Surveillance & Public Safety Platform using AI" at the Department of Software Engineering, Faculty of Information Technology, The University of Lahore, Lahore, Pakistan, to fulfil the partial requirements of the degree of BS in Software Engineering.

Supervisor Name: Muhammad Jehanzeb

Signature: ....................................

Date: ....................................

=== Dedication
This project is dedicated to our parents and families, whose love, prayers and sacrifices stand behind everything we have achieved, and whose encouragement carried us through every difficult week of this work. We also dedicate it to our supervisor, Muhammad Jehanzeb, whose guidance and patience shaped this project from a proposal into a working system. Finally, we dedicate it to everyone who works to make our cities safer and fairer through the careful use of technology.

=== Acknowledgement
We sincerely acknowledge the guidance and continuous support of our supervisor, Sir Muhammad Jehanzeb, Department of Software Engineering, The University of Lahore. His regular reviews, honest feedback and commitment throughout the development of this project were invaluable, and we are grateful for the time he gave to reading our work and helping us sharpen our ideas.

We also thank Dr. Sundas Shahzeen and the Department of Software Engineering for their administrative support, clear guidelines and coordination of the Final Year Project process.

We are thankful to our families and friends, whose encouragement, patience and moral support kept us focused and motivated during this demanding project.

>> Date: ________________

=== Abstract
Vehicle crime and traffic disorder are growing problems in the cities of Pakistan, and the camera systems that exist today depend almost entirely on reading number plates. When a plate is dirty, damaged, badly lit, blurred or deliberately changed, these systems lose the vehicle. In the housing towns, where many families now live, recordings alone do not answer the question that matters after a robbery or an accident: which vehicle was it, and where is it now? Residents have no simple way to call for help or to report a vehicle and see that somebody acts.

This project designs, builds and tests the Intelligent Vehicle Verification, Surveillance & Public Safety Platform (IVVSP). A vision service detects and tracks vehicles with YOLO11 and ByteTrack, finds number plates with a detector fine-tuned on Pakistani plates, and lets several readers vote on the text, two of them trained by the team. An image model (OpenCLIP) with small heads trained by the team records the colour, body type, make and model of each vehicle and a 512-value appearance signature, so a vehicle can still be found when its plate cannot be read. A FastAPI back end with PostgreSQL applies rules for watchlisted and cloned plates, plates on the wrong vehicle, speed, unusual gate visits, wrong-way driving and stopping, raises alerts and supports a full case workflow. A second network trained by the team watches the roads for crashes; when it sees one, the staff of the zone get an alarm with pictures, the steps to follow and the vehicles that left the scene. A society can have several gates: the platform joins entries and exits into visits, whichever gates are used, and handles residents and visitor passes. After a robbery, staff enter the place and the time and see the vehicles that were near, the suspicious ones first, even if a car returned with another plate. An owner can lock a parked vehicle in the app and is asked at once if a camera sees it move. Seven staff roles with editable permissions work in a React dashboard with two-factor sign-in and a tamper-evident audit log. Citizens use an app and a website, in English and Urdu, to check a plate, call security for help, report vehicles and incidents by text or voice, and follow each report against a deadline. A security report shows whether the cameras, records and answer times of a town are in order. A gate computer keeps working when the network fails and uploads its queue when the link returns.

The final version reads 43 of 46 photographs of Pakistani plates exactly (93.5%), and in live video from two fixed cameras it read the plates of 59 of 65 passing vehicles. The complete vision pipeline runs at 6.2 frames per second on a four-core processor without a graphics card. The API served 500 simulated users at 216 requests per second with a 95th-percentile response of 41 ms and no errors, and every main query answers within 350 ms on ten million detections. All <<TOTAL>> automated tests pass. The platform installs on one server with Docker. The project shows that a multi-signal, citizen-connected approach to vehicle verification is practical on modest, locally hosted hardware.

=== Area of Project
This project covers the following areas of Computer Science and Software Engineering:

- Artificial Intelligence and Machine Learning
- Computer Vision and Image Processing
- Full-Stack Web Application Development
- Mobile Application Development
- Intelligent Transportation Systems
- Edge Computing and Offline Operation
- Information Security and Privacy Engineering

**Technologies Used**

Table: Technologies used
| Category | Technologies |
| Web front end | React 19, Vite 8, Ant Design 6, Leaflet maps (react-leaflet 5) |
| Citizen app and website | Expo SDK 58 (React Native 0.88), React Native Paper 5, Expo Router; one code base, English and Urdu |
| Public site | Static HTML and CSS built with a small Node.js script, English and Urdu |
| Back end | Python 3.12, FastAPI 0.168, SQLAlchemy 2.1, Pydantic 2.14, Uvicorn |
| Database | PostgreSQL 17 |
| AI / ML | Ultralytics 8.4 (YOLO11, ByteTrack), PyTorch 2.15, OpenCV 5.1, OpenCLIP (ViT-B/16), EasyOCR 1.7, fast-plate-ocr, faster-whisper 1.2 |
| Real time and messages | WebSockets, Expo push service, signed webhooks |
| Deployment | Docker Compose, Caddy (HTTPS), GitHub Actions |
| Security | JWT, bcrypt, TOTP two-factor authentication, AES-256-GCM, SHA-256 hash chain |
| Testing | pytest, coverage.py, custom load generator |
| Version control and tools | Git, GitHub, Visual Studio Code, Chrome DevTools, Expo Go |

=== TOC

=== LOF

=== LOT
