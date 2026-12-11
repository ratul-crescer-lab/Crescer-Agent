# 03 Match

**Inputs:** the structured note.
**Process:** compare each action item with open tasks for the same owner. Words in common above 50% means the same task: update it ("done now", "blocked") instead of adding a new card. Status words in the note ("completed", "done") move a task forward. A later note never moves a finished task backward.

Also list the active decisions that share a topic with the task (`related_decisions` on the task), so a reader sees them beside it. The code does not judge whether the task goes against one. That judgement is for a person, or for chat when someone asks.

**Not done yet:** noticing that two items in one note seem to disagree (for example an action to ask someone, and a decision to tell them something). Both appear on the meeting page for a person to see.

**Outputs:** for each item: create or update. No file is written here.
