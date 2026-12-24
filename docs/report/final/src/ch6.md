# Tools and Techniques
> This chapter describes the tools used to build IVVSP and the techniques that make it work: the computer vision models and how they were adapted to Pakistani plates, the rules that turn detections into alerts, the security mechanisms, and the engineering practices that kept the code reliable.

Choosing tools for this project meant balancing capability against two hard limits: modest hardware and an academic budget. Every tool below is free to use, and every model runs on an ordinary computer. Section 6.1 lists the tools, Section 6.2 explains the techniques, Section 6.3 explains why the technology differs from the Phase 1 plan, and Section 6.4 describes the development practices.

## Tools
The tools fall into five groups: languages and frameworks, AI libraries, data storage, client technologies and development tools. Table {tab+1} lists them with the reason each was chosen.

Table: Tools used and why they were chosen {w=22,26,52}
| Group | Tool | Why it was chosen |
| Language | Python 3.12 | One language for the AI service and the back end, with the best computer vision ecosystem. |
| Back end | FastAPI, Uvicorn, Pydantic | Fast asynchronous web framework; request validation and OpenAPI documentation generated from type hints (Ramírez, 2024). |
| Database access | SQLAlchemy 2 | Typed models that also generate the ERD and data dictionary in Chapter 4. |
| Database | PostgreSQL 17 | Reliable relational database with JSON columns, trigram and composite indexes, and LISTEN/NOTIFY for real-time events. |
| Detection | Ultralytics YOLO11 | Accurate real-time detector that runs within 4 GB of GPU memory (Jocher & Qiu, 2024). |
| Tracking | ByteTrack | Keeps one identity per vehicle across frames, including low-confidence boxes (Zhang et al., 2022). |
| OCR | PyTorch, fast-plate-ocr, EasyOCR | The team's own plate recogniser trained in PyTorch (Paszke et al., 2019), a recogniser trained on plates of more than 60 countries (Ankandrew, n.d.) and a general reader (JaidedAI, 2020), combined by a vote. |
| Vehicle details | OpenCLIP (ViT-B/16) | An open image model (Cherti et al., 2023) whose output is read by small heads that the team could train on a processor. |
| Image processing | OpenCV | Video decoding, cropping and resizing. |
| Speech | faster-whisper | Efficient implementation of the Whisper speech recogniser that runs on the CPU (Radford et al., 2023). |
| Web client | React 19, Vite, Ant Design, Leaflet | Component-based dashboard, fast builds, a complete component library and maps. |
| Citizen client | Expo, React Native, React Native Paper | One code base for Android, iOS and the citizen website; Expo Go for quick testing on phones. |
| Public site | HTML, CSS and a small Node.js script | A site without a framework loads quickly and needs no upkeep. |
| Installation | Docker Compose, Caddy | The same installation on a laptop and on a server; HTTPS certificates that renew themselves. |
| Testing | pytest, coverage.py | Readable tests, fixtures for a real test database, statement and branch coverage. |
| Tools | Git and GitHub, Visual Studio Code, Chrome DevTools | Version control and code review, editing and debugging; GitHub Actions runs the checks for every pull request. |

## Techniques
This section explains the main techniques used in the system, in the order a detection passes through them.

### Vehicle Detection and Tracking
Each frame is passed to YOLO11 (medium), which returns bounding boxes for the COCO classes car, motorcycle, bus and truck. ByteTrack then links the boxes into tracks, so that one vehicle crossing the frame is one track with one identifier. A vehicle is reported once, when its plate has been read with confidence or when its track ends. The tracker's settings were adjusted for cameras that deliver only a few frames per second. Reporting per track rather than per frame sends far less data to the server and avoids counting the same vehicle many times.

### Plate Detection Fine-Tuned for Pakistan
Generic plate detectors miss many Pakistani plates, which vary in size, colour and layout. The project fine-tuned a YOLO plate detector on public datasets of Pakistani plates supplemented with the team's own labelled images. The detector runs on the picture of each tracked vehicle that still needs a plate.

### Plate Reading by a Vote
The first version used EasyOCR alone and read only 45.7% of the test photographs exactly. The team then trained a compact plate recogniser: a convolutional network that takes a 64 × 128 pixel plate image and predicts each character position separately (up to three letters and four digits), so it handles both one-line and two-line plates. It was trained on 250 real plate crops, whose labels were checked by eye, plus synthetic plates generated during training, and read 32 of 37 real validation crops exactly (86.5%). Together with EasyOCR it reached 95.7% on the photographs.

Live video was harder: on the test video this second version read only 17 of 65 vehicles. Three changes brought the final 59 of 65. A third reader was added, trained by its authors on plates of more than 60 countries, which is much better on small and tilted plates. The readers now vote: each adds its confidence to its answer, EasyOCR counts for half and is asked only when the other two differ, and the answer with the highest total wins. And the plate is read at fixed time intervals while the vehicle is in view, with every valid reading of a track as a vote for the final plate, character by character.

Motorcycle plates remained the weakest, because they are small, nearly square and carry the letters above the digits. A fourth reader was therefore trained for them. It is a small network that looks for each of the seven characters with its own attention map, so it doesn't matter on which line a character stands. No labelled set of Pakistani motorcycle plates exists, so it learned from 51,000 plates drawn by a script in 28 fonts and made as small, blurred and tilted as on a street camera. It reads each plate nine times, with slightly different cuts and rotations, and averages the results. It votes only on plates that are nearly square.

A reading is accepted only if it matches the plate pattern used in Pakistan, two or three letters and three or four digits:

$$ plate = [A–Z]{2,3} [0–9]{3,4}

The API itself accepts the wider pattern of one to four letters and one to six digits, so that staff can also enter unusual plates by hand.

### Vehicle Type, Colour, Make and Model
The type of a vehicle is the class that YOLO assigned most often over its track, which smooths out single-frame mistakes. For the other details, the best picture of the vehicle goes through OpenCLIP, an image model trained by its authors on 400 million pictures with captions. It turns the picture into 512 numbers. Small linear heads, trained by the team, read the details from these numbers: colour (trained on the Vehicle-Rear set and mixed with the model's own knowledge of colour words), body type, and make and model (trained on pictures of vehicles in Karachi, for 33 models that are common in Pakistan). A make and model below 80% confidence is left empty. For motorcycles only the type is given, because most of the picture is the rider. The first version read the colour by counting pixels in the HSV colour space and was right for fewer than half of the labelled vehicles; the new method is right for 85%.

### Search by Description
A witness often remembers a vehicle but not its plate. Staff can write what was seen, for example "red Mehran near Gate 2 last night". The server recognises colours, body types, makes, models, places, times and parts of a plate in the sentence, including some Roman Urdu words, and shows which words it could not use. Full matches are listed first, followed by near ones, such as a maroon car when a red one was asked for. The method uses fixed word lists rather than a language model, so its answers can be explained and no text leaves the server.

### Matching by Appearance
The same 512 numbers also serve as the appearance signature of a vehicle, after a rotation that the team trained so that pictures of one vehicle from two cameras come close together. Two sightings a and b are compared by cosine similarity:

$$ sim(a, b) = (a · b) / (‖a‖ ‖b‖)

Because the vectors have unit length, this is simply their dot product. The search takes the sightings within 24 hours of the chosen one, inside the user's zones, ranks them by similarity and keeps those above 0.5, a limit chosen from the measurements in Section 5.5.4. Signatures of different versions of the image model are never compared.

### Cloned Plate Detection
When a plate is detected, the rule engine looks for the same plate at a different camera within the last hour. The distance d between the two cameras is the great-circle (haversine) distance, and the implied speed is that distance divided by the time between the sightings:

$$ v = d / Δt

If the cameras are at least 1 km apart and v is above 120 km/h, at least one of the two vehicles is carrying a copied plate, and a high-severity clone alert is raised that shows both sightings with their type and colour side by side.

### Plate on the Wrong Vehicle
A clone is seen only when both vehicles pass cameras. A second rule therefore compares each vehicle with the registration record of its plate. If the camera clearly saw a motorcycle where the record holds a car, another make, or a colour that light cannot explain, a mismatch alert names the difference. The rule accepts only confident readings and treats close colours, such as white, silver and grey, as the same, because a false alarm costs a guard's trust. In this project the records are invented demonstration data.

### Gates and Visits
A gate camera is tied to a gate and a direction. Each plate it reads is a passage, and passages are joined into visits that belong to the society, not to the gate: the entry opens a visit and the next exit at any gate closes it. A repeated reading of a waiting car within two minutes is ignored. Passages are placed by the time at which they happened, so a gate that was offline can deliver its events later and the visits still come out right. A visit whose exit was never seen is marked so after a time limit that the society sets. Four situations raise an alert: a pass used at the wrong gate, an entry at night without a pass, a visitor who stays after the pass has ended, and a vehicle that is not a resident's and passes the same camera four times within an hour.

### Behaviour on Lanes
Staff draw lanes on a camera's picture and mark the direction of travel and whether stopping is allowed. The behaviour rules use the tracks that the pipeline already has. A vehicle that keeps moving against the direction of its lane raises a wrong-way alert, and one that stands for 20 seconds in a lane where stopping is not allowed raises a stopping alert. Distances are measured in lengths of the vehicle's own box, so the rules work for near and far vehicles. The average speed between two cameras is checked against the limit of the zone and is marked as advisory, because the cameras are not certified speed meters.

### Accident Detection
The first plan was to find collisions from the tracks: two boxes that meet and then stop. It failed on real crashes, for two reasons. The detector loses about one in four of the crashing vehicles, because a car that spins, rolls over or is hidden by dust no longer looks like a car. And in ordinary traffic boxes overlap all the time.

The final method therefore looks at the whole picture. A small network based on ResNet-18 (He et al., 2016) sees 18 grey pictures from 4.7 seconds of video, taken as six groups of three. Three pictures in a row show how things move; the six groups show what came before and after. The result is a map of the scene that says, for each place, how likely it is that an accident happened there. The network judges a moment 2.8 seconds after it has passed, because the time after a crash tells most: vehicles stand still at odd angles, and others stop. Each group is computed once and used again for the next moments, so the network can run three times a second beside the other models.

When the map is above a limit, the camera program sends an alarm with pictures from before, during and after, and an enlarged view of the place. The tracked vehicles next to the place are named as the vehicles in the accident, and they are followed for 45 seconds. A vehicle that drives away in that time is marked as having left the scene. One that the tracker merely loses at the place is not.

The network was trained on real crashes seen by street cameras, from the ACCIDENT benchmark (Picek et al., 2026), whose licence allows non-commercial use only. Every training step also shows it ordinary traffic. The clips were divided by video, so that no scene appears both in training and in testing.

### Vehicles Without a Readable Plate
A plate can be missing, covered or too dirty to read. Two rules then use the appearance signature of Section "Matching by Appearance". If a vehicle on the watchlist as stolen was seen before, a later sighting without a plate that looks the same raises an alert of medium severity, which says that it is only a likeness. And if a vehicle without a plate leaves the scene of an accident, later sightings that look like it are offered as leads. Staff compare the pictures and decide.

### Searching Around an Incident
An incident is a place and a time. The server takes the enabled cameras within a radius around the place (500 metres, unless staff choose another) and collects their detections from 30 minutes before to 30 minutes after. Detections with the same plate, or without a plate but with the same look, become one vehicle. Then it collects reasons for each vehicle, for example:

- its plate is on the watchlist, belongs to a different vehicle or was seen in two distant places;
- it was near another incident of the last 30 days, with the same plate or, judged by its look, with another one;
- it left through a gate soon afterwards, or had neither a resident nor a pass behind it;
- it drove dangerously, or it fits what a witness saw.

Each reason has points, and the points only decide the order of the list. Staff see the reasons in words and no score, because a number would look like a proof. A vehicle that is in the area on 8 or more of the last 30 days most likely belongs to somebody who lives or works there, so being near two incidents counts little for it. Two pictures count as the same vehicle above a similarity of 0.6. This is stricter than the search for one vehicle, because one incident search makes thousands of comparisons.

### Parked Lock
The owner locks a vehicle by hand, or sets hours for every night. When a camera reads the plate of a locked vehicle, the owner is asked whether they are driving, and staff see an alert. Three cases would be false alarms and are left out: a camera that looks at the parked vehicle all night, recognised because its box in the picture hasn't moved; a nightly lock that begins while the owner is still on the way home; and a sighting in the first minute after locking. If the vehicle is at an exit, staff and the guard of the gate are told before the owner answers. Only an owner whose papers were checked can use the lock. That is why a theft report from this page reaches the watchlist at once, while a report about any other plate waits for staff.

### Calls, Deadlines and Camera Evidence
A call for help is stored as an alert of its own type, so it uses the queue, the escalation and the audit log that already exist. The phone sends its position again while the call is open.

Each report and complaint gets a deadline that depends on its type, from 12 hours for a stolen plate to 72 hours for a complaint without a category. When the deadline passes, senior staff and the citizen are told. The citizen says when the event happened and how exact that time is. From this the server looks up the cameras within 300 metres and shows staff the vehicles and the dangerous driving that they saw. An answer that did not help can be sent back once within 14 days.

### Security Report
The report is worked out from records that exist already, so nobody fills it in. The hours a camera worked come from the changes of its state in the audit log. If a gate computer recorded without a network and sent its records later, these hours count as working. A camera that is connected but saw no vehicle for 24 hours is named as well, because it may be covered or turned away. The answer times come from the first action of staff on each alert. What the system cannot know, such as the number of trained guards, stays as an empty line on the PDF.

### Speech-to-Text for Complaints
Voice complaints are transcribed on the server by the Whisper "small" model in its faster-whisper implementation, using 8-bit integer arithmetic on the CPU so that the GPU remains free for video. A keyword-based classifier then suggests a category (reckless driving, illegal parking, signal violation, road hazard or other) from the transcript, which the citizen can change before submitting.

### Security Techniques
Several standard techniques protect accounts and data:

- **Password hashing.** Passwords are hashed with bcrypt at cost factor 12 (Provos & Mazières, 1999), so a stolen database does not reveal them.
- **Permissions.** Each request is checked twice: whether the role has the permission, and whether the record belongs to the person's society, zones or gates. Stored pictures and documents follow the same rules as the record they belong to.
- **Device keys.** Every camera has its own key, which works for that camera only and can be withdrawn. Links to live video are signed and expire after 60 seconds.
- **Tokens.** Signed JSON Web Tokens identify users (Jones et al., 2015): access tokens last 60 minutes and refresh tokens 7 days, and logged-out tokens are placed on a server-side deny-list.
- **Two-factor sign-in.** Super, society and zone admins use time-based one-time passwords from an authenticator app (M'Raihi et al., 2011), with single-use recovery codes; a used code cannot be replayed. Citizens confirm each sign-in with a code sent by email.
- **Encryption of personal data.** CNIC numbers, phone numbers and owner names are encrypted with AES-256 in GCM mode (Dworkin, 2007). A keyed hash of the same value is stored alongside, so duplicates can be found without decrypting.
- **Tamper-evident audit log.** Each audit entry stores a SHA-256 hash of its content together with the previous entry's hash, so changing or deleting any entry breaks the chain, which the Audit Logs page can verify.
- **Rate limiting, lockout and headers.** Each IP address may make 100 requests per minute; five wrong passwords lock an account for 15 minutes; responses carry security headers that block framing and content sniffing.

### Real-Time Updates
The dashboard keeps a WebSocket connection to the API. When any API process stores a detection or an alert, it publishes the event through PostgreSQL's NOTIFY command; every API process listens, and forwards the event to its connected dashboards, filtered by each user's permissions, zones and gates. This allows several API processes to share one live feed without an extra message broker.

Messages to phones and to other systems go through an outbox table. A background task sends them, signs each webhook with HMAC-SHA256 over the time and the content, and tries a failed message again after 30 seconds, 2 minutes, 10 minutes, 1 hour and 6 hours. Addresses inside the server's own network are refused unless the installation allows them, so that a webhook cannot be used to reach internal services.

### Offline Operation at the Edge
The edge agent writes every detection to a local SQLite database in write-ahead-log mode before sending it, so nothing is lost even if the power fails. A background thread sends the oldest events in batches of up to 200 and deletes them only after the server confirms receipt. Each event carries a client-generated identifier, and the server ignores identifiers it has already stored, which makes repeated uploads safe.

### Retention and Archive
A daily task deletes detections after 90 days and finished reports after 365 days, unless they belong to a live case. A closed case is written to an archive file after 180 days: a ZIP with the case as data and all its files, whose SHA-256 hash is stored so that a later change can be noticed. The super admin can change these periods, and the audit log is never deleted.

### Urdu
The citizen app and the public site can be used in Urdu. The whole layout turns from right to left, while plates, phone numbers and times keep their order inside a sentence. All texts live in one list, and a script fails if a sentence of the app has no Urdu version.

## Changes from the Phase 1 Plan
Phase 1 named Node.js with Express, MongoDB and TensorFlow. The finished system uses FastAPI, PostgreSQL and PyTorch instead. Table {tab+1} gives the reasons. The functions, the interfaces and the measured targets of Phase 1 did not change.

Table: Technology of the Phase 1 plan and of the finished system {w=18,20,20,42}
| Part | Phase 1 plan | Finished system | Reason |
| Back end | Node.js, Express | Python, FastAPI | The AI services are in Python. One language means one set of rules for plates and one set of tools, and FastAPI generates the API documentation that NFR-20 asks for from the code itself. |
| Database | MongoDB | PostgreSQL | Cases, alerts, visits and staff are strongly related records. Foreign keys and transactions protect them, and trigram and composite indexes meet the 500 ms target at ten million rows. |
| AI library | TensorFlow | PyTorch | YOLO11, EasyOCR and OpenCLIP are published for PyTorch; converting them would add work and risk without a benefit. |
| Live events | Socket.io | WebSocket with PostgreSQL NOTIFY | A standard that browsers support directly, without another server. |
| Citizen client | Mobile app | Mobile app and website from one code base | Not everybody can or wants to install an app. |

The first back end was in fact written in Node.js and is still in the repository for reference. The FastAPI service replaced it, and nothing uses it any more.

## Development Practices
The team worked on a single Git repository with feature branches and descriptive commit messages. The API contract was kept in an OpenAPI file generated from the code, so the web and mobile clients were built against the same, always current, specification. Work reached the main branch through pull requests, for which GitHub runs the API tests, builds the three websites and starts the complete server. Configuration and secrets live in environment files that are excluded from version control, and the application refuses to start in production mode with unsafe settings such as a default secret key or development sign-in codes. Diagrams for this report were generated from the code and from a single requirements specification, which kept the documentation consistent with the system as it changed.

## Chapter Summary
This chapter described the tools behind IVVSP and the techniques that turn camera video into verified, secure and actionable information: detection and tracking, plate detection and reading by a vote, vehicle details, appearance-based matching, clone and mismatch detection, gate visits, lane rules, speech recognition, layered security, real-time messaging, offline operation and retention. It also explained why the technology differs from the Phase 1 plan.
