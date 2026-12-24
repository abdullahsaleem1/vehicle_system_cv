# User Manual
> This chapter is a practical guide to using IVVSP. It explains how to install and start the system, then walks through the staff dashboard for each role, the citizen app and website, and the public site. The screenshots were taken from the running system, filled with invented data about a town called Ravi Gardens.

IVVSP has three user interfaces. Staff use the web dashboard in a browser. Citizens and residents use the IVVSP app on Android or iOS, or the same screens as a website. Anyone can read the public site, which introduces the system and links to the citizen website. Section 8.1 is for the person who installs the system; the remaining sections are for its users.

## Installation and Start-Up
This section is for the technical administrator who sets up IVVSP on a server or on a demonstration laptop.

### Requirements
One computer can run the database, the API and all three websites. Without cameras, 2 processor cores, 4 GB of memory and 40 GB of disk are enough to start with. It needs Docker with Compose, Python 3 and Git LFS. Each camera program uses about 2 GB of memory; on four processor cores without a graphics card it handles 4 to 7 pictures a second, which is enough for a gate, where vehicles slow down or stop. An NVIDIA graphics card is recommended for more cameras. Users need only a current browser or a recent Android or iOS phone.

### Installation Steps
These steps start the whole system on one computer, with demonstration data:

1. Get the code and run `git lfs pull`, which fetches the plate models.
2. Run `python deploy/setup.py`. It writes the settings file `deploy/.env` with fresh secret keys.
3. Run `docker compose -f deploy/compose.yaml up -d --build`. This builds and starts the database, the API and the websites.
4. Run `python deploy/check.py`. It looks at the running system from outside and reports anything that is wrong.
5. Run `docker compose -f deploy/compose.yaml exec api python scripts/seed.py --print`. It fills in the invented town and shows the demonstration passwords once.

The staff dashboard is then at https://console.localhost, the citizen website at https://app.localhost and the public site at https://localhost. The browser warns about the certificate, because the computer made it itself; accept it once for each address, starting with https://api.localhost/docs.

On a real server, point four names at it (the main name, and the same name with app, console and api in front), give the name and the mail account to `setup.py` with `--domain`, `--email`, `--smtp-host` and `--smtp-user`, and leave out the demonstration data. Certificates are then requested and renewed automatically. Create the first account with `scripts/create_admin.py`. The file deploy/README.md lists the exact commands, including updates and restoring a backup.

Keep a copy of `deploy/.env` in a second, safe place. Personal data is encrypted with a key in this file, so a backup cannot be read without it. The API makes a database backup every day and keeps the last seven; copy them, and the pictures, to another machine.

### Connecting Cameras
1. In the dashboard, open Zones & Devices, register the camera with its stream address, and create a device key for it.
2. Put the key on a line of its own in `deploy/cameras/cameras.txt`. A video file can stand in for a camera during a demonstration.
3. Start the camera programs with `docker compose -f deploy/compose.yaml --profile cameras up -d --build`.

A small computer at the gate can run the camera program instead. It keeps its records while the network is down and sends them when the connection returns.

### Email for Sign-In Codes
Citizens receive their sign-in and verification codes by email, through the mail account given to `setup.py`. On a demonstration computer without a mail account, the code is shown on the page instead. This must not be used on a real server.

## Signing In to the Dashboard
Open the dashboard address in a browser. The sign-in page (Figure {fig+1}) asks for the official email address and password issued by your administrator.

![Dashboard sign-in page](../../screens/dash_login.png){w=150}

Super admins, society admins and zone admins must use two-step verification. At the first sign-in you scan a QR code with an authenticator app (for example Google Authenticator or Microsoft Authenticator) and save eight recovery codes in a safe place. Later, after your password, the page asks for the 6-digit code shown in the app (Figure {fig+1}). If you lose your phone, choose "Lost your phone? Use a recovery code"; each recovery code works once. Other staff can turn two-step verification on under Account security.

![Two-step verification during sign-in](../../screens/dash_login_2fa.png){w=150}

After five wrong passwords in a row the account is locked for 15 minutes; an administrator can unlock it sooner in User Management. "Forgot password?" sends a 6-digit code to your email address, with which you choose a new password. A session lasts 60 minutes, and the page warns you five minutes before it ends.

## The Dashboard Layout
Every page has the same layout. The menu on the left lists only the modules your role may use. The top bar shows where you are, a green "Live" sign while the real-time connection is open, the help button, the notification bell and your name. Your profile menu holds Account security and Sign out. Table {tab+1} shows the modules of each role as the system is delivered; a super admin can change them (Section "Role Permissions").

Table: Dashboard modules of each role by default {w=34,11,11,11,11,11,11}
| Module | Society admin | Zone admin | Control room | Field officer | Gate guard | Auditor |
| Dashboard, Live Monitor | Yes | Yes | Yes | Yes | No | No |
| Alerts, Incidents, Road Safety, Patrol, Watchlist, Vehicle Tracking | Yes | Yes | Yes | Yes | No | No |
| Citizen Reports | Yes | Yes | No | Yes | No | Read only |
| Gate Log | Yes | Yes | Read only | No | Own gates | Read only |
| Visitor Passes | Yes | Yes | No | No | Own gates | No |
| Residents | Yes | Yes | No | No | No | No |
| Cases | Yes | Yes | No | Own cases | No | No |
| Audit Logs, Security Report | Yes | Yes | No | No | No | Yes |
| Zones & Devices, Societies & Gates, User Management | Yes | No | No | No | No | No |
| Help & Guide | Yes | Yes | Yes | Yes | Yes | Yes |

The super admin has every module, and is the only role with Role Permissions, Contact Requests, Webhooks and Privacy & Compliance. Every role except the super admin sees only its own society, zones or gates.

### Getting Help
Hold the pointer over any button or field for a moment, or move to it with the Tab key, and a short text says what it does. The question mark in the top bar opens the guide at the part about the page you are on (Figure {fig+1}). Type a word such as "escalate" or "evidence" to search it. Help & Guide in the menu shows the same guide as a page.

![The guide, opened with the help button on the Alerts page](../../screens/dash_help.png){w=150}

## Super Admin Guide
The super admin owns the platform: every society, zone, camera and account. The pages described here look the same for other roles, which see the parts that belong to them.

### System Overview
After signing in, the super admin sees the System Overview (Figure {fig+1}). The cards count registered zones, cameras online, today's detections, active alerts, cases that are not closed and cases resolved this week; click a card to open its module. Below them, the Alert Trend chart shows the alerts of the last seven days or 12 hours, and System Health shows the server's processor, memory, response time and camera connections, refreshed every 30 seconds.

![System Overview of the super admin](../../screens/dash_admin_dashboard.png){w=150}

### Live Monitor
The Live Monitor (Figure {fig+1}) shows what the cameras see. The camera wall lists every camera you may see, with its status; click a camera to open its live view. The Detection Stream lists vehicles as they are reported, with plate, colour, body type and, where it is recognised, make and model. "Plate unreadable" and "No plate in view" mark vehicles without a plate; they can still be found by description. Use the filters to show one zone, one camera or only flagged vehicles, and Pause to stop the stream while you read it. In the figure, two demonstration videos play as cameras and the other cameras are not connected.

![Live Monitor with the camera wall and detection stream](../../screens/dash_live.png){w=150}

### Handling Alerts
Alerts are raised automatically in these situations:

- a plate on the watchlist is seen;
- one plate is seen at two places too far apart to drive between, which suggests a cloned plate;
- the vehicle does not look like the one registered with its plate (Plate Mismatch);
- a vehicle drives against its lane, stops where stopping is not allowed, or goes faster than the zone's limit;
- a visitor uses the wrong gate, stays past the end of the pass, or a car enters at night without one;
- a citizen reports a suspicious vehicle;
- a camera sees a possible accident;
- a citizen calls for help, reports a verified vehicle stolen, or a locked vehicle moves;
- a vehicle without a readable plate looks like a stolen one on the watchlist. This is only a likeness, so its severity is medium.

The Alert Management page (Figure {fig+1}) counts new, acknowledged, escalated and closed alerts and lists them with severity, plate, reason, zone and age. Acknowledge an alert to show that you are dealing with it. An alert that nobody acknowledges within 30 minutes is escalated to senior administrators by itself.

![Alert Management](../../screens/dash_alerts.png){w=150}

Click an alert to open its details: the picture, plate, vehicle, camera, time, reason and history. The buttons at the bottom acknowledge it, escalate it, link it to a case, or dismiss it with a reason. Figure {fig+1} shows a mismatch: the plate belongs to a silver Corolla, but the camera saw a Daihatsu Cuore. Compare the picture with the plate's record. If the plate was misread, correct it on the sighting and the alert closes by itself.

In this report the number plates in photographs are blurred. The system shows them clearly to signed-in staff.

![A plate on the wrong vehicle](../../screens/dash_alert_mismatch.png){w=150}

For a wrong-way alert, the picture marks the vehicle that raised it (Figure {fig+1}).

![Details of a wrong-way alert](../../screens/dash_alert_wrongway.png){w=150}

### Accidents and Dangerous Driving
When a camera reports a possible accident, a red alarm with a sound opens on every page of the dashboard, for the admins of the society and the zone, the control room and the field officers of the zone. It shows the pictures, the place and the time. Figure {fig+1} shows the page behind it, here with a recorded crash from the ACCIDENT benchmark that the camera program found by itself. Work through it in this order:

![An accident found by the camera, with the steps to follow](../../screens/dash_accident.png){w=150}

1. Click Open and respond and look at the pictures. The camera can be wrong: if there is no accident, press No, false alarm. The camera is then stricter at that spot for 30 days, so that the same thing doesn't set it off again.
2. If someone may be hurt, call 1122 first; on a phone, the Call 1122 button dials it. Then press I have called 1122, so that nobody calls twice. The system does not call by itself.
3. Press Yes, it is an accident, and write down how many people are hurt.
4. Look at the vehicles. One marked Left the scene drove away after the accident. Without a readable plate, the page offers later pictures of vehicles that look the same; compare them before you act.
5. Vehicles that were near at the time are listed as possible witnesses.

An alarm that nobody answers within 3 minutes goes to the senior administrators.

The Road Safety page has three tabs. Accidents lists all accidents and their state. Repeat drivers lists the vehicles that drove dangerously more than once; Send a warning tells the resident who registered the vehicle, and the warning is kept in the audit log. Dangerous roads shows on a map where most accidents and dangerous driving were recorded, so that the society knows where a speed breaker, a sign or a guard would help. An alert that was dismissed is not counted against anyone.

### Calls for Help
When a citizen presses SOS in the app, a red bar with a sound appears at the top of every page. Click Open (Figure {fig+1}). The panel shows what is wrong, who is calling and where; the place moves on the map if the caller moves.

![A call for help](../../screens/dash_sos.png){w=150}

1. Press I am on it. The caller sees at once that security has the call.
2. Ring the number, or open Directions.
3. Vehicles nearby lists the vehicles that the cameras around the caller have just seen.
4. When it is over, press Close the call and write what happened. Only staff can close a call; "I am safe" from the caller is shown to you first.

If nobody takes the call within 2 minutes, senior administrators are told and the caller is asked to ring 15.

### Finding Vehicles near an Incident
Use Incidents after a robbery, a theft or a hit and run. Click Record an incident, choose what happened, enter the time and click the place on the map. The page (Figure {fig+1}) then lists the vehicles that the cameras around the place saw.

![The vehicles near a robbery, with the reasons to check one of them first](../../screens/dash_incident.png){w=150}

Read the reasons under each vehicle. In the figure, the first car carries a plate that belongs to another vehicle, and it looks like cars that were near two earlier robberies with other plates. The order is a suggestion of where to look first; it doesn't prove anything. If a witness saw the vehicle, write for example "white Civic" and click Search. Widen the area or the time if the list is short. Follow shows where the vehicle went. Tick the vehicles that matter and click Open a case.

### Watchlist
The Watchlist (Figure {fig+1}) holds the plates of interest. Click Add plate, enter the plate, choose a reason, add notes and, if needed, an expiry date and a responsible officer. From then on, any camera that reads the plate raises a high-severity alert. A plate that a citizen reports as lost or stolen joins the list only after staff have checked the proof of ownership.

![Watchlist of plates of interest](../../screens/dash_watchlist.png){w=150}

### Vehicle Tracking
Vehicle Tracking finds a vehicle by its plate or by its description. With a plate, the result (Figure {fig+1}) shows the vehicle's profile, its registration record (demonstration data), its route between cameras on the map and its sightings. Every search is saved in the audit log, and control room operators must also give a reason.

![Tracking a plate that was seen at places too far apart](../../screens/dash_tracking.png){w=150}

Without a plate, choose By description and write what was seen, for example "white hatchback near Gate 1 today" (Figure {fig+1}). The page shows how it understood the words, then the vehicles that fit every detail. Below them come possible matches, where the camera could not read a detail or the colour is close.

![Finding a vehicle by description](../../screens/dash_describe.png){w=150}

Click a sighting to see its picture and plate, and vehicles at other cameras that look the same (Figure {fig+1}). If the plate was misread, choose "Wrong plate? Correct it". The alerts and the gate log then follow the corrected plate.

![A sighting, with vehicles that look the same](../../screens/dash_sighting.png){w=150}

### Citizen Reports
Reports from the citizen app and website arrive in Citizen Reports (Figure {fig+1}): suspicious vehicles, lost or stolen plates and traffic complaints. The counters show new, under review, linked, resolved and rejected reports. Under the state of each open report stands the time that is left to answer it; late ones are red, and the line above the table opens only those.

![Citizen Reports queue](../../screens/dash_reports.png){w=150}

Open a report to read it, view its photos or voice note, and see what the cameras saw near its place at that time (Figure {fig+1}). Full search opens the same place and time as an incident. Then choose Start review, Create case, Resolve or Reject. You can add a message for the citizen, who sees every step in the app and can send the report back once if the answer did not solve the problem.

![A complaint, with its deadline and what the cameras saw](../../screens/dash_complaint.png){w=150}

For a lost or stolen plate (Figure {fig+1}), check the attached proof first: Verify & resolve puts the plate on the watchlist, and Reject keeps it off.

![A stolen plate waiting for the ownership check](../../screens/dash_report_stolen.png){w=150}

### Cases
Investigation Cases (Figure {fig+1}) lists all cases with their status, priority, zone and officer. Click New case to open one, or create it from an alert or a report so that they are linked.

![Investigation Cases](../../screens/dash_cases.png){w=150}

The case page (Figure {fig+1}) shows the progress (Open, In Progress, Under Review, Closed), the details, and tabs for Evidence, Notes and the Timeline of everything that happened. An admin assigns an officer here. When the officer submits the case, the admin either approves and closes it, with a note on the outcome, or returns it for rework. Summary PDF downloads a record of the case. A closed case moves to the archive when its retention period is over. It can still be read there, and Archive file downloads everything in it.

![A case waiting for review](../../screens/dash_case_review.png){w=150}

### Zones and Devices
Zones & Devices (Figure {fig+1}) defines the zones on a map and the cameras in them. Each zone has a speed limit, the plate confidence needed to raise an alert, and the time window of the cloned-plate check.

![Zones & Devices with the zone map](../../screens/dash_zones.png){w=150}

On the Cameras tab (Figure {fig+1}), register a camera with its name, zone, position and stream address, and test the connection. For a gate camera, also choose the gate and whether the camera sees cars entering, leaving or both. The key icon creates the device key that the camera's program signs in with. A key works for one camera and can be withdrawn at any time.

![The Cameras tab](../../screens/dash_cameras.png){w=150}

The lane icon opens the lanes of a camera (Figure {fig+1}). Mark the corners of a lane on the camera's picture, then draw the arrow in the direction of travel. The camera then raises an alert when a vehicle drives against the arrow or, where you tick No stopping, when it stops for 20 seconds. The lane in the figure was drawn against the traffic on purpose, so that normal traffic shows how the alert works.

![Drawing a lane and its direction](../../screens/dash_lanes.png){w=150}

### Societies and Gates
A society has zones, a zone has gates and a gate has cameras (Figure {fig+1}). Add the society first, choose its zones, then add as many gates as it has. For each society you set how long a visitor and a resident may stay before a visit counts as "exit not seen", and the hours at night when a car without a pass raises an alert. The switch at the end of a gate's row stops or restarts its log.

![Societies & Gates](../../screens/dash_gates.png){w=150}

### User Management
User Management (Figure {fig+1}) lists the staff accounts with role, place of work, masked phone number and sign-in method. Add user creates an account with a role, the society, zones or gates the person works in, and a first password. Nobody can create an account stronger than their own. The icons at the end of a row edit the account, reset its password or two-step verification, unlock it, or deactivate it. Deactivating signs the person out at once.

![User Management](../../screens/dash_users.png){w=150}

### Role Permissions
Role Permissions (Figure {fig+1}) decides what each role may do. Tick or untick a permission and click Save changes. The server applies it from the next request, and menus change when the person reloads the page. Permissions that reach beyond one society, such as changing roles, stay with the super admin. Use defaults brings back the delivered settings.

![Role Permissions](../../screens/dash_roles.png){w=150}

### Contact Requests
Requests for a demonstration, sent from the public site, and citizens' requests to delete their data arrive in Contact Requests (Figure {fig+1}). Answer by email, then mark the request as handled with a short note.

![Contact Requests](../../screens/dash_contacts.png){w=150}

### Webhooks
A webhook sends events, such as a new alert or a car passing a gate, to another system (Figure {fig+1}). Click Add webhook, enter the address and choose the events. Copy the signing secret when it appears, because it is shown once; the other system uses it to check that a message is genuine. The first icon in a row sends a test message and the second shows the latest messages with their results. Messages that fail are tried again for several hours.

![Webhooks](../../screens/dash_webhooks.png){w=150}

### Audit Logs
Every significant action, such as a sign-in, a search, an alert decision, a case change or an export, is written to the audit log (Figure {fig+1}). Filter by user, action or date, and export the result as CSV or PDF. Verify integrity checks the chain of entries: if one had been changed or deleted, the check reports where.

![Audit Logs](../../screens/dash_audit.png){w=150}

### Security Report
The Security Report (Figure {fig+1}) shows whether the security of the society works. Choose the period; problems come first, each with a line that says what to do. Cameras that were off, cameras that see no traffic, gates without a record, visitors without a pass, waiting residents, staff without two-step login and late answers are all found here. Download PDF makes a copy for the management or for an audit, with empty lines for what the system cannot know, such as the number of trained guards.

![Security Report of a society](../../screens/dash_readiness.png){w=150}

### Privacy and Compliance
Privacy & Compliance (Figure {fig+1}) holds the masking of CNIC numbers, phone numbers and citizen names, and the number of days that detections, closed cases, finished reports and the gate log are kept. Old detections, reports, visits and passes are deleted once a day, except what belongs to a case. Closed cases move to the archive. Before you start a purge by hand, the button shows how many records it would remove. The page also lists the citizens' consent records.

![Privacy & Compliance](../../screens/dash_privacy.png){w=150}

## Society Admin and Zone Admin Guide
A society admin runs one society: its zones, gates, cameras and staff, as well as its daily work. A zone admin supervises the daily work of one or more zones. Their dashboard (Figure {fig+1}) shows cameras, detections, active and escalated alerts, cases and new citizen reports, with the alerts that wait for an acknowledgement below.

![Dashboard of a zone admin](../../screens/dash_supervisor_dashboard.png){w=150}

### Approving Residents
People ask in the app to be listed as residents of a house. Residents (Figure {fig+1}) shows who is waiting. Check the house, then click Approve or Turn down. An approved resident can invite visitors, and their verified vehicles are logged as residents' cars.

![Residents waiting for approval](../../screens/dash_residents.png){w=150}

### Who Is Inside
The Visits tab of the Gate Log (Figure {fig+1}) lists the vehicles that are inside now, when and where they came in, and how long they have stayed. A car that enters at one gate and leaves at another is one visit. "Exit not seen" means that the car was never read leaving, so it no longer counts as inside.

![Vehicles inside the society now](../../screens/dash_visits.png){w=150}

### From Report to Case
To turn a citizen report into a case, open it in Citizen Reports, click Start review, check the photos and sightings, and click Create case. On the new case, choose an officer in "Assign to officer" and click Assign. The officer is notified, and the citizen sees that the report was assigned.

## Control Room Operator Guide
An operator watches the Live Monitor and answers alerts. The operator can also look for a vehicle, but must write a reason for each search by plate (Figure {fig+1}). The reason is kept in the audit log.

![An operator must give a reason for a search](../../screens/dash_operator_search.png){w=150}

## Gate Guard Guide
A guard sees two modules, for the gates they work at. The Gate Log (Figure {fig+1}) opens first. The gate cameras add entries and exits by themselves, and each line says whether the car belongs to a resident, has a pass or has none.

![Gate Log of a guard](../../screens/dash_guard.png){w=150}

If a plate was not read, for example because it is covered in mud, click Add by hand (Figure {fig+1}), choose Entered or Left and the gate, and type the plate.

![Adding an entry by hand](../../screens/dash_guard_add.png){w=150}

For a visitor who was not invited in the app, ask the resident, then click New pass in Visitor Passes (Figure {fig+1}). Enter the plate, the name, the house and the time. The pass works at the gates you choose.

![Making a visitor pass at the gate](../../screens/dash_guard_pass.png){w=150}

## Field Officer Guide
A field officer works on the cases assigned to them. The officer's dashboard (Figure {fig+1}) counts assigned cases, those not started, those in progress and those under review, followed by My Case Queue and Your Next Action.

![Field officer dashboard](../../screens/dash_officer_dashboard.png){w=150}

Open a case from My Cases and click Start investigation (Figure {fig+1}). Add notes as the work goes on, and upload photos, documents, sound or video of up to 20 MB each on the Evidence tab; each file is fingerprinted, so that a later change can be detected. When the work is complete, click Submit for review. At least one note or piece of evidence is needed, and only an admin can close the case.

![A case assigned to the officer](../../screens/dash_officer_case.png){w=150}

On patrol, open the Patrol page on a phone (Figure {fig+1}). Use my location puts the nearest open alerts first; the location stays in the browser. Press I am on it to take an alert, Pictures and 1122 to open an accident, Directions to open the place in Google Maps, and Add evidence to put a photo in one of your open cases. Check a plate shows whether a plate is on the watchlist.

![The Patrol page on a phone](../../screens/dash_patrol.png){h=95}

## Auditor Guide
An auditor reads the audit log, the gate log and the citizen reports of one society and cannot change anything. Use the filters in Audit Logs to follow one person or one kind of action, for example every search for a vehicle, and Verify integrity to prove that no entry was altered. The Security Report gives the same figures that the management sees.

## Citizen App and Website Guide
Citizens can call security for help, check a vehicle before buying it, report suspicious vehicles and stolen plates, file traffic complaints, monitor their own vehicles and, as residents of a society, invite visitors. The app has five tabs: Home, Check Vehicle, Advisories, Report and My Vehicles. Visitors opens from the Home screen.

### The Website and the Language
Everything in the app is also available in a browser, with the menu on the left on a wide screen (Figure {fig+1}).

![The citizen website in a wide window](img/app/app_web_home.png){w=150}

The app speaks English and Urdu. Choose the language at the top of the sign-in screen or later in your profile (Figure {fig+1}). In Urdu, the whole layout runs from right to left. Texts that people wrote, such as a report or an advisory, stay in the language they were written in.

!![The Home screen (left) and the progress of a complaint (right) in Urdu](img/app/ur_home.png|img/app/ur_report_tracking_end.png){h=84}

### Registering and Signing In
Open the app and tap Register (Figure {fig+1}, left). Enter your full name, email address, mobile number, CNIC and a password of at least 8 characters with a letter and a number. Read the privacy notice and tick the box to accept it; registration is not possible without consent. Your CNIC and phone number are stored encrypted.

!![Registering (left) and signing in (right) in the citizen app](img/app/app_register.png|img/app/app_login.png){h=84}

After registering, and every time you sign in, a 6-digit code is sent to your email address (Figure {fig+1}, left). Enter it within 10 minutes; after five wrong attempts you must request a new code. You then arrive at the Home screen (right), with large buttons for the most common tasks, a quick plate check, quick actions and your recent reports.

!![Entering the emailed code (left) and the Home screen (right)](img/app/app_verify_code.png|img/app/app_home.png){h=84}

### Calling for Help
In danger, tap the red SOS button on the Home screen and choose what is happening (Figure {fig+1}, left). The security staff of your town get your location and your phone number. Keep the screen open. It turns green when somebody has taken your call (right). Tap I am safe now when the danger is over.

SOS does not call the police. The buttons for Police 15 and Rescue 1122 are on the same screen. If nobody answers within 2 minutes, or if you are outside the towns that use IVVSP, the app asks you to ring them.

!![Calling for help (left) and the answer of the security staff (right)](img/app/app_sos.png|img/app/app_sos_taken.png){h=84}

### Checking a Vehicle
On the Check Vehicle tab, type a plate in the form LHR-1234, or tap Scan plate to read it with the camera (Figure {fig+1}), and tap Check Status.

!![Check Vehicle (left) and the plate scanner (right)](img/app/app_check_empty.png|img/app/app_plate_scanner.png){h=84}

The result shows one of three statuses. Clear (Figure {fig+1}, left) means the vehicle is registered and not reported; the make, model, colour and year are shown so that you can compare them with the vehicle in front of you. Stolen (right) means the plate is on the watchlist: do not buy or approach the vehicle, call the police on 15, and use Report a sighting to send its location.

!![A clear vehicle (left) and a stolen vehicle (right)](img/app/app_check_clear.png|img/app/app_check_stolen.png){h=84}

Unregistered (Figure {fig+1}, left) means the plate is not in the registry, so the vehicle should be treated with caution. Owner details are never shown. The Advisories tab (right) shows road closures, diversions and safety notices for your city.

!![An unregistered plate (left) and traffic advisories (right)](img/app/app_check_unregistered.png|img/app/app_advisories.png){h=84}

### Making a Report
The Report tab (Figure {fig+1}, left) offers three kinds of report and tells you what each needs. If anyone is in immediate danger, call the police or rescue first using the buttons at the bottom. Track reports (right) shows each report with its steps: received, under review, assigned, under investigation and resolved. A message from the staff appears with its step. Each report also shows the date by which you were promised an answer, and says so if it is late.

!![Choosing a report (left) and tracking your reports (right)](img/app/app_report_hub.png|img/app/app_report_tracking.png){h=84}

To report a suspicious vehicle (Figure {fig+1}), enter its plate. Describe what you saw, give the location (tap Use my current location or type it), add up to five photos or short videos, and tap Submit Report. You receive a reference number, and officers see your report together with recent camera sightings of the plate.

!![Reporting a suspicious vehicle: the vehicle (left) and the location and evidence (right)](img/app/app_suspicious_form.png|img/app/app_suspicious_form_end.png){h=84}

If your number plate or your vehicle has been stolen, use Lost or stolen number plate (Figure {fig+1}). Enter the plate and what happened, where it was last seen, and your police station or FIR reference if you have one, and attach a photo of your registration document as proof of ownership. Staff check your proof first and then put the plate on the watchlist, so that every camera raises an alert when it reads it. You can ask to be contacted urgently if it is seen.

!![Reporting a lost or stolen plate: the plate (left) and the proof of ownership (right)](img/app/app_lost_plate_form.png|img/app/app_lost_plate_form_end.png){h=84}

For reckless driving, illegal parking, a signal violation or a road hazard, use Traffic complaint (Figure {fig+1}). Describe what happened in writing, or tap Record voice note and speak; the app transcribes it and suggests the type. Choose when it happened, because staff look at what the cameras saw at that time. Add the place, the vehicle if known, and any photos, then tap Submit complaint.

!![Filing a traffic complaint: the voice note, the time and the place (left) and the vehicle and photos (right)](img/app/app_complaint_form.png|img/app/app_complaint_form_end.png){h=84}

If a report was answered but the problem is still there, tap It is not solved under it and say what is wrong. The report opens again with a new deadline (Figure {fig+1}). This works once, within 14 days of the answer.

![A complaint that the citizen has sent back](img/app/app_report_reopened.png){h=95}

### Monitoring Your Vehicles
On My Vehicles (Figure {fig+1}, left), tap Add to register a vehicle you own. Enter the plate, the make, model, year and colour, and add a clear photo of the vehicle showing its plate (right). Once your ownership is verified, you are notified when an IVVSP camera reads the plate, and the vehicle card shows its detections and alerts. Detection history lists each sighting with time and place.

!![My Vehicles (left) and adding a vehicle (right)](img/app/app_vehicles.png|img/app/app_add_vehicle_form_end.png){h=84}

Turn on Parked lock when you leave the vehicle, or Lock it every night and choose the hours. If a camera sees the vehicle move, you get a message that asks whether it is you driving (Figure {fig+1}, left). Yes, it is me opens the lock. No, it is stolen puts the plate on the watchlist at once and tells the security staff and the guards at the gates; from then on you get a message whenever a camera sees it (right). Tell the police as well, and do not follow the vehicle yourself. When it is found, tap I have it back.

!![The question to the owner (left) and a vehicle reported stolen (right)](img/app/app_is_it_you.png|img/app/app_vehicle_stolen.png){h=84}

### Inviting Visitors
If you live in a society that uses IVVSP, open Visitors (Figure {fig+1}, left) and add your home with its house number. After the society approves you, tap Invite (right): enter the visitor's name and plate, choose the day, the time and how long the pass lasts, and tick gates only if the visitor may not use every gate. The gate camera recognises the plate, so your visitor does not have to wait for a call. Cancel pass ends a pass early.

!![Expected visitors (left) and inviting one (right)](img/app/app_visitors.png|img/app/app_invite.png){h=84}

### Your Profile
The Profile screen (Figure {fig+1}) shows your details as IVVSP holds them, with the CNIC partly hidden, the language, your sign-in security and the privacy notice. You can also ask here for your account and data to be deleted. Sign out from here when using a shared phone.

![The citizen profile screen](img/app/app_profile.png){h=95}

## The Public Site
The public site (Figure {fig+1}) explains IVVSP to residents and to the managers of societies, in English and Urdu. It links to the citizen website, answers common questions, and has a form with which a society can ask for a demonstration. Its Transparency page shows live totals, such as how many reports were received and resolved, without any plates or names.

![The public site](../../screens/site_en.png){w=150}

## Troubleshooting
Table {tab+1} lists the problems users are most likely to meet and what to do about them.

Table: Common problems and solutions {w=38,62}
| Problem | Solution |
| "Too many requests" message | More than 100 requests were made in a minute from your connection. Wait one minute and try again. |
| Account locked after wrong passwords | Wait 15 minutes, or ask an administrator to unlock the account in User Management. |
| Authenticator code not accepted | Check that the phone's clock is set automatically; codes are valid for 30 seconds. Use a recovery code if the phone is lost. |
| Sign-in code email not received | Check the spam folder; tap Resend code after the countdown. Codes expire after 10 minutes. |
| "Live" indicator is grey | The real-time connection was lost. It reconnects automatically; reload the page if it does not. |
| Camera shown as offline | Check that the camera's program is running, that its device key is still valid and that it can reach the camera. A gate computer keeps recording offline and uploads later. |
| Plate shown as "Plate unreadable" | The plate was too small, blurred or hidden. Search by description, or open a sighting and look at the vehicles that look the same. A guard can add the entry by hand. |
| Photo upload refused | Reports accept photos (JPEG, PNG, WebP, HEIC) and short MP4 or MOV videos; proof documents may be JPEG, PNG or PDF. At most 5 files per report. |
| A plate was read wrongly | Open the sighting in Vehicle Tracking and choose "Wrong plate? Correct it". Alerts and the gate log follow the new plate. |
| A visitor's pass is not recognised | Check the plate on the pass, its times and its gates in Visitor Passes. If the plate differs, make a new pass. |
| A page is missing from the menu | Your role may not open it. A super admin can change this in Role Permissions; reload the page afterwards. |

## Chapter Summary
This chapter explained how to install IVVSP and how each kind of user works with it: the super admin who owns the platform, the society and zone admins who run daily work, the control room operator, the gate guard, the field officer, the auditor, and the citizen who uses the app or the website. The troubleshooting table covers the problems users are most likely to meet.
