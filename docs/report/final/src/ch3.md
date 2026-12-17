# Use Case Analysis
> This chapter analyses how each kind of user interacts with IVVSP. It identifies the actors, presents the aggregated use case diagram of the whole system and then gives, for each of the 19 functional requirements, a use case diagram and a structured use case description with flows, exceptions and conditions.

Use cases describe the system from the outside: who uses it, what they want to achieve and what happens, step by step, when they try. They connect the requirements of Chapter 2 to the design of Chapter 4 and to the use case tests of Chapter 5. Use case UC-nn always corresponds to requirement FR-nn.

## Introduction
The analysis was done in three steps. First, the actors were identified from the user classes in Section 2.2.3. Second, the whole system was drawn as one aggregated diagram to show the boundaries of each actor's work. Third, every functional requirement was expanded into its own diagram, showing the supporting use cases and their «include» and «extend» relationships, and into a description table with the fields required by the project template.

## Actors
IVVSP has six actors. Four are people and two are systems that start interactions on their own.

Table: Actors of the system {w=20,15,65}
| Actor | Type | Role in the system |
| Super Admin | Primary, human | Configures the platform, creates staff accounts, sets privacy and retention rules, sees every zone. |
| Zone Admin | Primary, human | Runs one zone: alerts, citizen reports, watchlists, cases and officer assignment. |
| Officer | Primary, human | Investigates the cases assigned to them and sends them for review. |
| Citizen | Primary, human | Uses the mobile app to check plates, report incidents, register vehicles and follow outcomes. |
| AI Engine | Supporting, system | The vision service that sends detections, plate readings, attributes and appearance signatures. |
| Edge Device | Supporting, system | A camera site that queues detections locally and synchronises them after an outage. |

## Aggregated System Use Case Diagram
Figure {fig+1} shows all nineteen use cases inside the system boundary. Staff actors are on the left and work mainly with the operational use cases UC-01 to UC-09; the citizen and the two system actors are on the right and work with UC-10 to UC-19. To keep the diagram readable, each actor is linked only to the use cases that it starts; secondary participation is shown in the individual diagrams.

![Aggregated use case diagram of IVVSP](../../diagrams/fr/uc_all.png){w=150}

## Individual Use Case Diagrams and Descriptions
The following subsections present the nineteen use cases. Each has a short introduction, its diagram and a description table with the fields required by the template: identifier, related requirement, name, actors, description, preconditions, main flow, alternative flows, exceptions and postconditions.

@uc_sections

## Chapter Summary
This chapter identified six actors and analysed the nineteen use cases of IVVSP, first together in the aggregated diagram and then one by one with diagrams and descriptions. The main flows, alternatives and exceptions documented here guided the design in Chapter 4 and became the basis of the use case tests in Chapter 5.
