# Slot-change lifecycle

Labels: `wayfinder:grilling`
Status: closed

## Question

How should notifications track slot creation, edits, type changes, deletion, and cancellation?

## Resolution

Scheduling or editing a slot never immediately alerts the user. Jarvis maintains alerts for the slot's current time: a 10-minute heads-up and a start-time alert. Focus slots also keep their end check-in. Editing must update the scheduled alerts silently so they fire at the actual slot time; deletion or cancellation removes any pending alerts.
