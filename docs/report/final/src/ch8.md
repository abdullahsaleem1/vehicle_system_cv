# User Manual
> This chapter is a practical guide to using IVVSP. It explains how to install and start the system, then walks through the administration dashboard for each staff role and the citizen mobile app, screen by screen. Every screenshot was taken from the running system.

IVVSP has two user interfaces. Staff (super admins, zone admins and field officers) use the web dashboard in a desktop browser. Citizens use the IVVSP mobile app on Android, on iOS or in a mobile browser. Section 8.1 is for the person who installs the system; the remaining sections are for its users.

## Installation and Start-Up
This section is for the technical administrator who sets up IVVSP on a server or on a demonstration laptop.

### Requirements
The server needs Windows 10/11 or Linux, 16 GB of RAM (32 GB recommended), an NVIDIA GPU with at least 4 GB of memory for the video service, PostgreSQL 17, Python 3.12 and Node.js. Users need only a current web browser (Chrome, Edge or Firefox) or a recent Android or iOS phone.

### Installation Steps
The repository includes scripts for every step. They are run once, in this order:

1. Create the Python environment and install the dependencies listed in services/api/requirements.txt.
2. Run scripts/init_env.py. It creates the configuration file (.env) with a fresh secret key and encryption keys. Keep this file private and back it up: personal data cannot be decrypted without its keys.
3. Start PostgreSQL (infra/db.ps1 on the demonstration laptop), run scripts/init_db.py to create the tables, then scripts/seed.py to create the first super admin account, the zones, the cameras and demonstration data.
4. Start the API with infra/start_api.ps1 and the dashboard with npm run dev in the web-dashboard folder (or serve its built files from a web server).
5. Start one camera worker per camera, giving the camera name and its stream address, or start an edge agent for cameras with an unreliable connection.
6. For the mobile app, set the API address in the app's .env file and start it with npx expo start; scan the QR code with the Expo Go app, or build an installable package.

### Email for Sign-In Codes
Citizens receive their sign-in and verification codes by email. Enter the SMTP server, user name and app password of the sending mailbox in the configuration file. Until this is done, codes are written to the server log, which is suitable for testing only.

## Signing In to the Dashboard
Open the dashboard address in a browser. The sign-in page (Figure {fig+1}) asks for the official email address and password issued by your administrator.

![Dashboard sign-in page](../../screens/dash_login_filled.png){w=150}

Staff accounts are protected by two-step verification. The first time you sign in you are asked to scan a QR code with an authenticator app (for example Google Authenticator or Microsoft Authenticator) and to save eight recovery codes in a safe place. On every later sign-in, after your password the page asks for the 6-digit code shown in the app (Figure {fig+1}). If you lose your phone, choose "Lost your phone? Use a recovery code"; each recovery code works once.

![Two-step verification during sign-in](../../screens/dash_login_2fa.png){w=150}

If a password is entered wrongly five times in a row, the account is locked for 15 minutes; a super admin can unlock it sooner from User Management. "Forgot password?" sends a reset link to your email address.

## The Dashboard Layout
Every dashboard page has the same layout. The menu on the left lists only the modules your role may use. The top bar shows where you are, a green "Live" indicator while the real-time connection is open, the notification bell and your name; your profile menu holds Account Security and Sign out. The main area shows the selected module. Table {tab+1} shows which modules each role sees.

Table: Dashboard modules available to each role {w=40,20,20,20}
| Module | Super admin | Zone admin | Field officer |
| Dashboard | Yes | Yes | Yes |
| Live Monitor | Yes | Yes | No |
| Alerts, Citizen Reports, Watchlist, Vehicle Tracking | Yes | Yes (own zone) | No |
| Cases | All cases | Own zone | My Cases (assigned only) |
| Zones & Devices, User Management, Privacy & Compliance | Yes | No | No |
| Audit Logs | Yes | Own zone | No |
| Help & Guide | Yes | Yes | Yes |

## Super Admin Guide
The super admin manages the whole platform: every zone, every camera and every user account.

### System Overview
After signing in, the super admin sees the System Overview (Figure {fig+1}). The cards at the top count registered zones, cameras online, today's detections, active alerts, cases waiting for review and cases resolved this week; click a card to open the related module. Below them, the Alert Trend chart shows alerts for the last seven days or 24 hours, and the System Health panel shows server CPU, memory, API response time and camera connectivity, refreshed every 30 seconds.

![System Overview dashboard of the super admin](../../screens/dash_super_admin_dashboard.png){w=150}

### Live Monitor
The Live Monitor (Figure {fig+1}) shows what the cameras see. The camera wall on the left lists every camera in your scope with its status; click a camera to open its live view with boxes around detected vehicles. The Detection Stream on the right lists vehicles as they are reported, with plate, colour and type. Plates that could not be read are marked "Plate unreadable"; these vehicles can still be found later by their type, colour and appearance. Use the filters to show one zone, one camera or only flagged vehicles, and Pause to stop the stream while you read it.

![Live Monitor with the camera wall and detection stream](../../screens/dash_super_admin_live.png){w=150}

### Handling Alerts
Alerts are raised automatically when a watchlisted plate is seen, when the same plate appears at two places too far apart to drive between (a likely cloned plate), when the behaviour model flags an anomaly, or when a citizen reports a suspicious vehicle. The Alert Management page (Figure {fig+1}) counts new, acknowledged, escalated and closed alerts and lists them with severity, plate, reason, zone and age. Acknowledge new alerts promptly: the dashboard shows a 30-minute timer on each unacknowledged alert, and the Escalate button passes an alert to the super admin.

![Alert Management](../../screens/dash_super_admin_alerts.png){w=150}

Click an alert to open its details (Figure {fig+1}): the plate, vehicle, camera, time, the reason the alert was raised and its history. Use the buttons at the bottom to acknowledge the alert, escalate it, link it to a case, or dismiss it as a false alarm with a reason.

![Details of a watchlist alert](../../screens/dash_super_admin_alert_detail.png){w=150}

### Watchlist
The Watchlist (Figure {fig+1}) holds the plates of interest. Click Add plate, enter the plate, choose a reason (stolen, wanted or suspect), add notes and, if needed, an expiry date. From that moment any camera that reads the plate raises a high-severity alert. Plates reported stolen by citizens are added automatically and linked to the report. An entry can be edited or removed with the icons at the end of its row.

![Watchlist of plates of interest](../../screens/dash_super_admin_watchlist.png){w=150}

### Vehicle Tracking
Vehicle Tracking finds every sighting of a vehicle. Type a plate (or a partial plate) and click Track vehicle. The result (Figure {fig+1}) shows the vehicle's profile, its route on the map between cameras, and its sighting history. Click a sighting to see its snapshot and to search for visually similar vehicles, which finds the same vehicle at cameras where its plate was not readable.

![Vehicle Tracking result with the travel path on the map](../../screens/dash_super_admin_tracking_result.png){w=150}

### Citizen Reports
Reports sent from the mobile app arrive in Citizen Reports (Figure {fig+1}): suspicious vehicles, lost or stolen plates and traffic complaints. The counters show new, under review, linked to a case, resolved and rejected reports.

![Citizen Reports queue](../../screens/dash_super_admin_reports.png){w=150}

Open a report to read its details, view the attached photos or voice note, and see the cross-reference with surveillance: recent camera sightings of the reported plate (Figure {fig+1}). Then choose Start review, Create case, Resolve or Reject. The citizen sees each status change in the app.

![A citizen report with its surveillance cross-reference](../../screens/dash_super_admin_report_detail.png){w=150}

### Cases
Investigation Cases (Figure {fig+1}) lists all cases with their status, priority, zone and officer. Click New case to open one from scratch, or create it from an alert or a report so that they are linked automatically.

![Investigation Cases](../../screens/dash_super_admin_cases.png){w=150}

The case page (Figure {fig+1}) shows the progress bar (Open, In Progress, Under Review, Closed), the case details, and tabs for Evidence, Notes and the Timeline of everything that happened. An admin assigns an officer here. When the officer submits the case, the admin either approves and closes it (resolution notes are required) or returns it for rework. Summary PDF downloads a report of the case for court or for the record.

![Case details under review](../../screens/dash_super_admin_case_detail.png){w=150}

### Zones and Devices
Zones & Devices (Figure {fig+1}) defines the geographic zones on a map and the cameras that cover them. For each zone you set the speed limit, the minimum plate confidence needed to raise an alert and the window for the cloned-plate check. On the Cameras tab, register a camera with its name, zone, position and stream address; once a worker is started for it, it appears in the Live Monitor.

![Zones & Devices with the zone map](../../screens/dash_super_admin_zones.png){w=150}

### User Management
User Management (Figure {fig+1}) lists all staff accounts with role, zone, phone (masked) and two-step sign-in status. Add user creates an account with a role, a zone and an initial password, which the administrator passes to the new user; admins must set up two-step verification at their first sign-in. The icons at the end of a row edit the account, reset its password or two-step sign-in, unlock it, or deactivate it. Deactivating signs the user out immediately.

![User Management](../../screens/dash_super_admin_users.png){w=150}

### Audit Logs
Every significant action (sign-in, viewing personal data, alert handling, case changes, exports) is written to the audit log (Figure {fig+1}). Filter by user, action or date, and export the result as CSV or PDF. Verify integrity checks the hash chain: if any entry had been changed or deleted, the check reports where.

![Audit Logs](../../screens/dash_super_admin_audit.png){w=150}

### Privacy and Compliance
Privacy & Compliance (Figure {fig+1}) shows the role-based access matrix, the field masking settings for CNIC numbers, phone numbers and citizen names, and the data retention periods for detections, case data, citizen reports and the audit log. Detections older than their retention period are deleted automatically once a day unless they are linked to a case; the page shows how many would be deleted before an admin runs the purge manually.

![Privacy & Compliance](../../screens/dash_super_admin_privacy.png){w=150}

### Help & Guide
Help & Guide (Figure {fig+1}) is a searchable guide to every module, available to all roles. Type a word such as "escalate" or "evidence" to find the relevant section.

![Help & Guide](../../screens/dash_super_admin_help.png){w=150}

## Zone Admin Guide
A zone admin manages the operations of one zone. The pages work as described for the super admin, but every list shows only the zone admin's own zone. The dashboard (Figure {fig+1}) opens on the zone's operations: its cameras, today's detections, active and escalated alerts, pending cases and new citizen reports, with the alerts waiting for acknowledgement listed below.

![Zone admin dashboard](../../screens/dash_zone_admin_dashboard.png){w=150}

A typical task is to turn a citizen report into a case. In Citizen Reports (Figure {fig+1}), open the report, click Start review, check the photos and sightings, and click Create case.

![Citizen Reports seen by a zone admin](../../screens/dash_zone_admin_reports.png){w=150}

On the new case (Figure {fig+1}), choose an officer in "Assign to officer" and click Assign. The officer is notified and the case appears in the officer's My Cases.

![Assigning a case to an officer](../../screens/dash_zone_admin_case_detail.png){w=150}

## Field Officer Guide
A field officer works on the cases assigned to them. The officer's dashboard (Figure {fig+1}) shows assigned cases, those that need action, those in progress and those under review, followed by My Case Queue and Your Next Action.

![Field officer dashboard](../../screens/dash_officer_dashboard.png){w=150}

My Cases (Figure {fig+1}) lists only the cases assigned to the officer, sorted by priority.

![My Cases list of a field officer](../../screens/dash_officer_cases.png){w=150}

Open a case and click Start investigation (Figure {fig+1}). Add notes as the investigation progresses and upload evidence such as photos, documents or video on the Evidence tab; each file is fingerprinted so that later changes can be detected. When the work is complete, click Submit for review. Only an admin can close the case.

![A case assigned to the officer](../../screens/dash_officer_case_detail.png){w=150}

## Citizen Mobile App Guide
The IVVSP app lets citizens check a vehicle before buying it, report suspicious vehicles and lost plates, file traffic complaints and monitor their own vehicles. The app has five tabs at the bottom: Home, Check Vehicle, Advisories, Report and My Vehicles.

### Registering and Signing In
Open the app and tap Register (Figure {fig+1}, left). Enter your full name, email address, mobile number, CNIC and a password of at least 8 characters with a letter and a number. Read the privacy notice and tick the box to accept it; registration is not possible without consent. Your CNIC and phone number are stored encrypted.

!![Registering (left) and signing in (right) in the citizen app](img/app/app_register.png|img/app/app_login.png){h=115}

After registering, and every time you sign in, a 6-digit code is sent to your email address (Figure {fig+1}, left). Enter it within 10 minutes; after five wrong attempts you must request a new code. You then arrive at the Home screen (right), with large buttons for the most common tasks, a quick plate check, quick actions and your recent reports.

!![Entering the emailed code (left) and the Home screen (right)](img/app/app_verify_code.png|img/app/app_home.png){h=115}

### Checking a Vehicle
On the Check Vehicle tab, type a plate in the form LHR-1234, or tap Scan plate to read it with the camera (Figure {fig+1}), and tap Check Status.

!![Check Vehicle (left) and the plate scanner (right)](img/app/app_check_empty.png|img/app/app_plate_scanner.png){h=115}

The result shows one of three statuses. Clear (Figure {fig+1}, left) means the vehicle is registered and not reported; the make, model, colour and year are shown so that you can compare them with the vehicle in front of you. Stolen (right) means the plate is on the watchlist: do not buy or approach the vehicle, call the police on 15, and use Report a sighting to send its location.

!![A clear vehicle (left) and a stolen vehicle (right)](img/app/app_check_clear.png|img/app/app_check_stolen.png){h=115}

Unregistered (Figure {fig+1}, left) means the plate is not in the registry, so the vehicle should be treated with caution. Owner details are never shown. The Advisories tab (right) shows road closures, diversions and safety notices for your city.

!![An unregistered plate (left) and traffic advisories (right)](img/app/app_check_unregistered.png|img/app/app_advisories.png){h=115}

### Making a Report
The Report tab (Figure {fig+1}, left) offers three kinds of report and tells you what each needs. If anyone is in immediate danger, call the police or rescue first using the buttons at the bottom. Track reports (right) shows each report you have sent and its current status.

!![Choosing a report (left) and tracking your reports (right)](img/app/app_report_hub.png|img/app/app_report_tracking.png){h=115}

To report a suspicious vehicle (Figure {fig+1}), enter its plate; the app immediately tells you if the plate is already flagged. Describe what you saw, give the location (tap Use my current location or type it), add up to five photos or short videos, and tap Submit Report. You receive a reference number, and officers see your report together with recent camera sightings of the plate.

!![Reporting a suspicious vehicle: the vehicle (left) and the location and evidence (right)](img/app/app_suspicious_form.png|img/app/app_suspicious_form_end.png){h=115}

If your number plate or your vehicle has been stolen, use Lost or stolen number plate (Figure {fig+1}). Enter the plate and what happened, where it was last seen, and your police station or FIR reference if you have one, and attach a photo of your registration document as proof of ownership. The plate is placed on the watchlist immediately, so every camera will alert on it; you can ask to be contacted urgently if it is seen.

!![Reporting a lost or stolen plate: the plate (left) and the proof of ownership (right)](img/app/app_lost_plate_form.png|img/app/app_lost_plate_form_end.png){h=115}

For reckless driving, illegal parking, a signal violation or a road hazard, use Traffic complaint (Figure {fig+1}). Describe what happened in writing, or tap Record voice note and speak; the app transcribes it and suggests the type. Add the place, the vehicle if known, and any photos, then tap Submit complaint.

!![Filing a traffic complaint: the description and voice note (left) and the vehicle and photos (right)](img/app/app_complaint_form.png|img/app/app_complaint_form_end.png){h=115}

### Monitoring Your Vehicles
On My Vehicles (Figure {fig+1}, left), tap Add to register a vehicle you own. Enter the plate, the make, model, year and colour, and add a clear photo of the vehicle showing its plate (right). After an admin verifies your ownership, you are notified each time an IVVSP camera reads the plate, and the vehicle card shows its detections and alerts. Detection history lists each sighting with time and place.

!![My Vehicles (left) and adding a vehicle (right)](img/app/app_vehicles.png|img/app/app_add_vehicle_form_end.png){h=115}

### Your Profile
The Profile screen (Figure {fig+1}) shows your details as IVVSP holds them, with the CNIC partly hidden, your sign-in security and the privacy notice. Sign out from here when using a shared phone.

![The citizen profile screen](img/app/app_profile.png){h=115}

## Troubleshooting
Table {tab+1} lists the problems users are most likely to meet and what to do about them.

Table: Common problems and solutions {w=38,62}
| Problem | Solution |
| "Too many requests" message | More than 100 requests were made in a minute from your connection. Wait one minute and try again. |
| Account locked after wrong passwords | Wait 15 minutes, or ask a super admin to unlock the account in User Management. |
| Authenticator code not accepted | Check that the phone's clock is set automatically; codes are valid for 30 seconds. Use a recovery code if the phone is lost. |
| Sign-in code email not received | Check the spam folder; tap Resend code after the countdown. Codes expire after 10 minutes. |
| "Live" indicator is grey | The real-time connection was lost. It reconnects automatically; reload the page if it does not. |
| Camera shown as offline | Check that the camera's worker or edge agent is running and can reach the camera stream. An edge camera keeps recording offline and uploads later. |
| Plate shown as "Plate unreadable" | The plate was too small, blurred or hidden. Search by type, colour and time, or use the similar-vehicle search. |
| Photo upload refused | Reports accept photos (JPEG, PNG, WebP, HEIC) and short MP4 or MOV videos; proof documents may be JPEG, PNG or PDF. At most 5 files per report. |

## Chapter Summary
This chapter explained how to install IVVSP and how each kind of user works with it: the super admin who manages the platform, the zone admin who runs a zone's operations, the field officer who investigates cases, and the citizen who uses the mobile app. The troubleshooting table covers the problems users are most likely to meet.
