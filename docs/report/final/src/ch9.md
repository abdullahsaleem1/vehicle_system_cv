# Lessons Learnt and Future Enhancements
> This final chapter records what the team learnt while building IVVSP, both technical and about working as a team, and sets out the enhancements that would take the system further.

## Lessons Learnt
Building a system of this size over two semesters taught the team more than any single course. The lessons below are the ones we would pass on to the next group attempting a similar project.

### Technical Lessons
- **Measure before improving.** Our first plate reader looked acceptable in demonstrations but read fewer than half of the test plates exactly. Only after we built a labelled test set and measured each change did accuracy rise steadily. The lesson came twice: the reader that did well on photographs read only a quarter of the vehicles in moving video, which we learnt only when we measured that too. Test sets that look like the real task were the most valuable tool of the project.
- **Real data differs from datasets.** Models trained on public images struggled with Lahore traffic: small plates, motion blur, two-line plates and unusual fonts. A small amount of local, carefully checked data did more than a large amount of foreign data.
- **Design for failure.** Networks fail, cameras go offline and processes restart. Writing each detection to a local queue before sending it, and making uploads safe to repeat, cost little effort and removed a whole class of data loss.
- **Indexes decide performance at scale.** With ten million rows, the same query ran a thousand times faster after the right index was added. Testing with realistic data volumes early would have revealed this sooner.
- **Security is easier from the start.** Encrypting personal fields, hashing passwords and logging actions were straightforward when designed in, while adding two-factor sign-in late required changes to every client. A review near the end also found that a false stolen-plate report could have sent guards after an innocent driver; such reports now wait for staff.
- **Tests make change safe.** The automated suites let us restructure large parts of the back end late in the project with confidence; several bugs found during system testing would have reappeared without regression tests.

### Project and Team Lessons
- **Agree the interface first.** Fixing the API specification early let the dashboard, the mobile app and the back end be built in parallel by different team members.
- **Keep the scope honest.** A live connection to a national registry was not possible within a student project. Replacing it with clearly documented demonstration data kept the project on track.
- **Integrate often.** Problems appeared where parts met: photo uploads from the web version of the app, optional fields that one client sent empty, and sign-in tokens expiring mid-session. Integrating often rather than at the end exposed them while they were still cheap to fix.
- **Try every setting.** Late in the project we found three retention settings that could be saved but did nothing. A setting is finished only when a test shows its effect.
- **Write as you go.** Recording results and decisions during development made this report much easier to write and more accurate.

## Future Enhancements
Everything in the requirements of Chapter 2 has been built. The following steps go beyond them; most need a real site, a partner or data that a student project does not have.

### Towards a First Installation
- **Pilot at one society.** Install the platform at two or three gates and some street cameras for a month, measure plate reading and availability there, and let guards and residents say what should change. Count how often the first vehicle of an incident search was the right one.
- **A real vehicle registry.** Replace the demonstration records with an official source, under an agreement with its owner.
- **A link to emergency services.** Pass confirmed accidents and calls for help on to 1122 and 15, under an agreement with them.
- **Barrier control.** Open the barrier for residents and expected visitors. The webhook for each gate passage already exists; the controller and its safety rules depend on the site.

### Better Recognition
- **Local video.** Collect and label video of Pakistani gates by day, at night and in rain, and retrain the plate detector and the recogniser on it, above all for motorcycles.
- **More vehicle models.** Extend the 33 known models with pictures from the pilot.
- **Accidents on local roads.** Collect confirmed accidents and false alarms from the cameras of the pilot, by day, at night and in rain, and train the accident network on them. This also removes the limit to non-commercial use, which comes from the present training videos. Examples of hard braking would allow that rule to be measured and switched on.

### Larger Scale
- **Several towns.** Let societies share a watchlist and clone checks without sharing their residents' data.
- **Connection pooling.** Place a connection pooler in front of PostgreSQL for installations with thousands of users who are active at the same moment.
- **Privacy-preserving statistics.** Share traffic statistics with planners without revealing single journeys.

## Closing Remarks
IVVSP began as an idea for reading number plates and grew into a platform that connects gates, cameras, investigators and citizens. The team leaves the project with working software, measured results and a clear view of what remains to be done. We hope that future students will build on it, and that some of its ideas will one day help make Pakistan's towns and roads safer.
