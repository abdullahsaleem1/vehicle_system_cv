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
Vehicle crime and traffic disorder are growing problems in the cities of Pakistan, and the camera systems that exist today depend almost entirely on reading number plates. When a plate is dirty, damaged, badly lit, blurred or deliberately changed, these systems lose the vehicle. Citizens, for their part, have no simple and verifiable way to report a suspicious vehicle or a stolen plate to the people who could act on it.

This project designs, builds and tests the Intelligent Vehicle Verification, Surveillance & Public Safety Platform (IVVSP). Camera video is processed by a vision service that detects and tracks vehicles with YOLO11 and ByteTrack, finds number plates with a detector fine-tuned on Pakistani plates, and reads them with an ensemble of EasyOCR and a recogniser trained by the team. The service also records each vehicle's type and colour and a 512-value appearance signature, so a vehicle can still be followed between cameras when its plate cannot be read. A FastAPI back end with PostgreSQL stores every detection, applies watchlist, cloned-plate and behaviour-anomaly rules, raises alerts and supports a full case workflow. Officers and administrators use a React dashboard with role-based access, two-factor sign-in and a tamper-evident audit log; citizens use an Expo (React Native) app to check a plate, report suspicious vehicles and stolen plates, file traffic complaints by text or voice, and register their own vehicles for monitoring. An edge agent keeps working when the network fails and uploads its queue when the link returns.

The system was evaluated on real Lahore traffic video and on a set of 46 photographs of Pakistani plates. The plate reader reads 95.7% of the photographed plates exactly (99.1% of characters), the full vision pipeline runs at 22.4 frames per second on a 4 GB laptop GPU, and the API served 500 simulated users at 205 requests per second with a 95th-percentile latency of 69 ms and no errors. All 518 automated tests pass. The platform shows that a multi-signal, citizen-connected approach to vehicle verification is practical on modest, locally hosted hardware.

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
| Mobile front end | Expo SDK 58 (React Native 0.88), React Native Paper 5, Expo Router |
| Back end | Python 3.12, FastAPI 0.168, SQLAlchemy 2.1, Pydantic 2.14, Uvicorn |
| Database | PostgreSQL 17 |
| AI / ML | Ultralytics 8.4 (YOLO11, ByteTrack), PyTorch 2.15 with CUDA, OpenCV 5.1, EasyOCR 1.7, faster-whisper 1.2 |
| Real time | WebSockets (FastAPI) |
| Security | JWT, bcrypt, TOTP two-factor authentication, AES-256-GCM, SHA-256 hash chain |
| Testing | pytest, coverage.py, custom load generator |
| Version control and tools | Git, GitHub, Visual Studio Code, Chrome DevTools, Expo Go |

=== TOC

=== LOF

=== LOT
