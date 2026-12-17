# Lessons Learnt and Future Enhancements
> This final chapter records what the team learnt while building IVVSP, both technical and about working as a team, and sets out the enhancements that would take the system further.

## Lessons Learnt
Building a system of this size over two semesters taught the team more than any single course. The lessons below are the ones we would pass on to the next group attempting a similar project.

### Technical Lessons
- **Measure before improving.** Our first plate reader looked acceptable in demonstrations but read fewer than half of the test plates exactly. Only after we built a labelled test set and measured each change did accuracy rise steadily. A fixed test set, kept separate from training data, was the most valuable tool of the project.
- **Real data differs from datasets.** Models trained on public images struggled with Lahore traffic: small plates, motion blur, two-line plates and unusual fonts. A small amount of local, carefully checked data did more than a large amount of foreign data.
- **Design for failure.** Networks fail, cameras go offline and processes restart. Writing each detection to a local queue before sending it, and making uploads safe to repeat, cost little effort and removed a whole class of data loss.
- **Indexes decide performance at scale.** With ten million rows, the same query ran a thousand times faster after the right index was added. Testing with realistic data volumes early would have revealed this sooner.
- **Security is easier from the start.** Encrypting personal fields, hashing passwords and logging actions were straightforward when designed in, while adding two-factor sign-in late required changes to every client.
- **Tests make change safe.** The automated suites let us restructure large parts of the back end late in the project with confidence; several bugs found during system testing would have reappeared without regression tests.

### Project and Team Lessons
- **Agree the interface first.** Fixing the API specification early let the dashboard, the mobile app and the back end be built in parallel by different team members.
- **Keep the scope honest.** Some features in our first plan, such as a live national registry connection, were not possible within a student project. Replacing them with a clearly documented simulation kept the project on track.
- **Integrate often.** Problems appeared where parts met: photo uploads from the web version of the app, optional fields that one client sent empty, and sign-in tokens expiring mid-session. Integrating often rather than at the end exposed them while they were still cheap to fix.
- **Write as you go.** Recording results and decisions during development made this report much easier to write and more accurate.

## Future Enhancements
The following enhancements would make IVVSP ready for a real deployment and extend what it can do. They are grouped by priority.

### Short Term
- **Real registry integration.** Connect to the provincial excise and taxation vehicle registry, under an agreement, in place of the simulated registry.
- **Faster statistics.** Maintain a daily summary table so that the seven-day breakdown query, the one query above 500 ms, becomes instant.
- **Connection pooling.** Place a connection pooler in front of PostgreSQL and cap concurrent requests per process, removing the bottleneck found in stress testing.
- **Automatic escalation.** Escalate alerts on the server when nobody acknowledges them within the configured time, rather than relying on the dashboard timer and the manual Escalate button.
- **Urdu voice complaints.** Evaluate and tune speech recognition with recorded Urdu and mixed Urdu–English speech.

### Medium Term
- **Night and weather robustness.** Collect and label plates at night and in rain and fog, and retrain the plate detector and recogniser on them.
- **Automatic violation detection.** Use camera calibration to measure speed and detect red-light and lane violations, generating evidence for e-challans.
- **Push notifications.** Send mobile push notifications for report updates and vehicle sightings in addition to in-app notifications.
- **Containerised deployment.** Package the services as containers for repeatable installation on a cloud or on-premises server, with monitoring and alerting.

### Long Term
- **Multi-city federation.** Allow several cities to run their own instances while sharing watchlists and clone checks securely.
- **Predictive analytics.** Use historical detections to predict congestion and crime hotspots and to plan patrol routes.
- **Privacy-preserving analytics.** Apply techniques such as differential privacy to share traffic statistics with planners without revealing individual journeys.

## Closing Remarks
IVVSP began as an idea for reading number plates and grew into a platform that connects cameras, investigators and citizens. The team leaves the project with working software, measured results and a clear view of what remains to be done. We hope that future students will build on it, and that some of its ideas will one day help make Pakistan's roads safer.
