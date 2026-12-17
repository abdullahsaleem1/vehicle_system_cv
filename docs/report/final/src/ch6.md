# Tools and Techniques
> This chapter describes the tools used to build IVVSP and the techniques that make it work: the computer vision models and how they were adapted to Pakistani plates, the rules that turn detections into alerts, the security mechanisms, and the engineering practices that kept the code reliable.

Choosing tools for this project meant balancing capability against two hard limits: a 4 GB laptop GPU and an academic budget. Every tool below is free and open source, and every model runs on the project laptop in real time. Section 6.1 lists the tools, Section 6.2 explains the techniques, and Section 6.3 describes the development practices.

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
| OCR | EasyOCR, PyTorch | A general reader (JaidedAI, 2020) combined with the team's own plate recogniser trained in PyTorch (Paszke et al., 2019). |
| Image processing | OpenCV | Video decoding, cropping, colour space conversion. |
| Speech | faster-whisper | Efficient implementation of the Whisper speech recogniser that runs on the CPU (Radford et al., 2023). |
| Web client | React 19, Vite, Ant Design, Leaflet | Component-based dashboard, fast builds, a complete component library and maps. |
| Mobile client | Expo, React Native, React Native Paper | One code base for Android, iOS and the web; Expo Go for quick testing on phones. |
| Testing | pytest, coverage.py | Readable tests, fixtures for a real test database, statement and branch coverage. |
| Tools | Git and GitHub, Visual Studio Code, Chrome DevTools | Version control and code review, editing and debugging. |

## Techniques
This section explains the main techniques used in the system, in the order a detection passes through them.

### Vehicle Detection and Tracking
Each frame is passed to YOLO11 (medium), which returns bounding boxes for the COCO classes car, motorcycle, bus and truck. ByteTrack then links the boxes into tracks, so that one vehicle crossing the frame is one track with one identifier. A vehicle is reported once, when its track ends or when it has been seen long enough with a confident plate. Reporting per track rather than per frame sends far less data to the server and avoids counting the same vehicle many times.

### Plate Detection Fine-Tuned for Pakistan
Generic plate detectors miss many Pakistani plates, which vary in size, colour and layout. The project fine-tuned a YOLO plate detector on public datasets of Pakistani plates supplemented with the team's own labelled images. The detector runs on each vehicle crop that still needs a plate and, on high-resolution frames, on the full frame at 1280 pixels so that distant plates are not lost when the vehicle box is small.

### Plate Reading by an Ensemble
The first version used EasyOCR alone and read only 45.7% of test plates exactly. Two changes produced the final 95.7%. First, the team trained a compact plate recogniser: a convolutional network that takes a 64 × 128 pixel plate image and predicts each character position separately (up to three letters and four digits), so it handles both one-line and two-line plates. It was trained on 250 real plate crops, whose labels were checked by eye, plus synthetic plates generated during training, and reached 86.5% exact accuracy on real validation crops. Second, the two readers are combined: their readings are normalised to the Pakistani pattern of letters followed by digits, compared, and accepted when they agree within one character, with the more confident reading winning. Readings from several frames of the same track are then combined by voting.

A reading is accepted only if it matches the plate pattern used in Pakistan:

$$ plate = [A–Z]{1,4} [0–9]{1,6}

### Vehicle Type and Colour
The type of a vehicle is the class that YOLO assigned most often over its track, which smooths out single-frame mistakes. The colour is found by taking the body region of the vehicle (below the windows and inside the wheels), converting it to the HSV colour space, classifying each pixel into one of eleven named colours by its hue, saturation and value, and taking the most common class. White, black, grey and silver are separated by saturation and brightness, which matters because most cars in Pakistan are one of those four colours.

### Re-Identification by Appearance
For every reported vehicle, the detection model produces an appearance vector of 512 values from the vehicle's best crop, which is then normalised to unit length. Two sightings a and b are compared by cosine similarity:

$$ sim(a, b) = (a · b) / (‖a‖ ‖b‖)

Because the vectors are unit length, this is simply their dot product. The similar-sightings search takes the sightings within 24 hours of the chosen one (within the user's zone for zone staff), ranks them by similarity, keeps those above 0.75 and skips other frames of the same track, so an investigator can find a vehicle whose plate was unreadable at one camera but read at another.

### Cloned Plate Detection
When a plate is detected, the rule engine looks for the same plate at a different camera within the last hour. The distance d between the two cameras is the great-circle (haversine) distance, and the implied speed is that distance divided by the time between the sightings:

$$ v = d / Δt

If the cameras are at least 1 km apart and v is above 120 km/h, at least one of the two vehicles is carrying a copied plate, and a high-severity clone alert is raised that shows both sightings with their type and colour side by side.

### Speech-to-Text for Complaints
Voice complaints are transcribed on the server by the Whisper "small" model in its faster-whisper implementation, using 8-bit integer arithmetic on the CPU so that the GPU remains free for video. A keyword-based classifier then suggests a category (reckless driving, illegal parking, signal violation, road hazard or other) from the transcript, which the citizen can change before submitting.

### Security Techniques
Several standard techniques protect accounts and data:

- **Password hashing.** Passwords are hashed with bcrypt at cost factor 12 (Provos & Mazières, 1999), so a stolen database does not reveal them.
- **Tokens.** Signed JSON Web Tokens identify users (Jones et al., 2015): access tokens last 60 minutes and refresh tokens 7 days, and logged-out tokens are placed on a server-side deny-list.
- **Two-factor sign-in.** Admins use time-based one-time passwords from an authenticator app (M'Raihi et al., 2011), with single-use recovery codes; a used code cannot be replayed. Citizens confirm each sign-in with a code sent by email.
- **Encryption of personal data.** CNIC numbers, phone numbers and owner names are encrypted with AES-256 in GCM mode (Dworkin, 2007). A keyed hash of the same value is stored alongside, so duplicates can be found without decrypting.
- **Tamper-evident audit log.** Each audit entry stores a SHA-256 hash of its content together with the previous entry's hash, so changing or deleting any entry breaks the chain, which the Audit Logs page can verify.
- **Rate limiting, lockout and headers.** Each IP address may make 100 requests per minute; five wrong passwords lock an account for 15 minutes; responses carry security headers that block framing and content sniffing.

### Real-Time Updates
The dashboard keeps a WebSocket connection to the API. When any API process stores a detection or an alert, it publishes the event through PostgreSQL's NOTIFY command; every API process listens, and forwards the event to its connected dashboards, filtered by each user's zone. This allows several API processes to share one live feed without an extra message broker.

### Offline Operation at the Edge
The edge agent writes every detection to a local SQLite database in write-ahead-log mode before sending it, so nothing is lost even if the power fails. A background thread sends the oldest events in batches of up to 200 and deletes them only after the server confirms receipt. Each event carries a client-generated identifier, and the server ignores identifiers it has already stored, which makes repeated uploads safe.

## Development Practices
The team worked on a single Git repository with feature branches and descriptive commit messages. The API contract was kept in an OpenAPI file generated from the code, so the web and mobile clients were built against the same, always current, specification. Configuration and secrets live in environment files that are excluded from version control, and the application refuses to start in production mode with unsafe settings such as a default secret key or development sign-in codes. Diagrams for this report were generated from the code and from a single requirements specification, which kept the documentation consistent with the system as it changed.

## Chapter Summary
This chapter described the tools behind IVVSP and the techniques that turn camera video into verified, secure and actionable information: detection and tracking, Pakistani plate detection and ensemble reading, attribute estimation, appearance-based re-identification, clone detection, speech recognition, layered security, real-time messaging and offline operation.
